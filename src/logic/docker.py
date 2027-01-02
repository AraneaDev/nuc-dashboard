"""
The containers on this machine: how they are doing, and starting, stopping and restarting them.
"""

import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import docker
import requests

logger = logging.getLogger(__name__)

RETRY_S = 60                  # Docker can start after the dashboard, or be installed later
NO_STATS = (0.0, 0.0, 0)     # Percent of the processor, percent of memory, bytes of memory


class DockerManager:
    """Without Docker every list is empty and every action fails."""

    def __init__(self):
        self._told = False      # In the log, once
        self._stats: dict[str, tuple[float, float, int]] = {}      # By container, of the last time they were asked for
        self._seen: list | None = None      # Which containers there were at the last full look, and their state
        self._known: list[dict[str, Any]] = []
        self.client = None
        self._tried = 0.0
        self._connect()

    def _connect(self):
        self._tried = time.monotonic()
        try:
            self.client = docker.from_env()
        except Exception as e:      # Not installed, not running or not allowed
            if self._told:
                logger.debug(f"Docker not available: {e}")
            else:
                logger.warning(f"Docker not available: {e}")
            self._told = True

    @property
    def available(self) -> bool:
        """Whether Docker answers."""
        return self.client is not None

    def _calculate_stats(self, container) -> tuple[float, float, int]:
        """Docker samples a container for about a second to answer this."""
        try:
            stats = container.stats(stream=False)
            now, before, memory = stats['cpu_stats'], stats['precpu_stats'], stats['memory_stats']
            used = now['cpu_usage']['total_usage'] - before['cpu_usage']['total_usage']
            passed = now['system_cpu_usage'] - before['system_cpu_usage']
            # percpu_usage is gone under cgroup v2; online_cpus replaces it
            cores = now.get('online_cpus') or len(now['cpu_usage'].get('percpu_usage') or []) or 1
            return (used / passed * cores * 100 if passed > 0 else 0.0,
                    memory.get('usage', 0) / memory.get('limit', 1) * 100, memory.get('usage', 0))
        except Exception:      # It can stop while Docker is looking
            return NO_STATS

    def get_containers(self, include_stats: bool = False) -> list[dict[str, Any]]:
        """All containers, also stopped ones. include_stats: measure the running ones again, which takes a second or
        two; else they come with the figures of the last time."""
        if not self.client and time.monotonic() - self._tried >= RETRY_S:
            self._connect()
        if not self.client:
            return []
        try:
            # One question for all of them. Only when something changed, or with their figures, each is asked for the rest
            seen = [(c['Id'], c.get('State'), c.get('Names'), c.get('Image')) for c in self.client.api.containers(all=True)]
            if seen == self._seen and not include_stats:
                return self._known
            containers = self.client.containers.list(all=True, ignore_removed=True)     # One can go between the two questions
            running = [c for c in containers if c.status == "running"]
            if include_stats:
                with ThreadPoolExecutor(max_workers=8) as pool:
                    self._stats = dict(zip([c.id for c in running], pool.map(self._calculate_stats, running), strict=True))
            images = {c[0]: c[3] for c in seen}
            self._known, self._seen = [self._describe(c, images.get(c.id) or "") for c in containers], seen
            return self._known
        except (docker.errors.DockerException, requests.RequestException) as e:
            logger.error(f"Error listing containers: {e}")
            self._seen = None
            return []

    def _describe(self, container, image: str) -> dict[str, Any]:
        cpu, memory, used = self._stats.get(container.id, NO_STATS) if container.status == "running" else NO_STATS
        state = container.attrs.get('State') or {}
        return {'restarts': container.attrs.get('RestartCount') or 0, 'exit_code': state.get('ExitCode') or 0,
                'name': container.name, 'status': container.status, 'id': container.short_id,
                'image': 'unknown' if not image or image.startswith('sha256:') else image,        # Without a name it gives a number
                'cpu_perc': cpu, 'mem_perc': memory, 'mem_usage': used}

    def _do(self, what: str, container_id: str, action: Callable) -> bool:
        if not self.client:
            return False
        try:
            action(self.client.containers.get(container_id))
            logger.info(f"Container {container_id}: {what}")
            return True
        except Exception as e:
            logger.error(f"Container {container_id}, {what}: {e}")
            return False

    def restart_container(self, container_id: str) -> bool:
        """Whether it worked. Docker waits ten seconds for a container to stop by itself."""
        return self._do("restart", container_id, lambda c: c.restart())

    def stop_container(self, container_id: str) -> bool:
        """Whether it worked; see restart_container."""
        return self._do("stop", container_id, lambda c: c.stop())

    def start_container(self, container_id: str) -> bool:
        """Whether it worked."""
        return self._do("start", container_id, lambda c: c.start())

    def usage(self) -> dict[str, int]:
        """What Docker keeps on the disk, in bytes. Takes it some seconds."""
        if not self.client:
            return {}
        found = self.client.df()
        return {'Images': found.get('LayersSize') or 0,
                'Containers': sum(c.get('SizeRw') or 0 for c in found.get('Containers') or []),
                'Volumes': sum(max((v.get('UsageData') or {}).get('Size') or 0, 0) for v in found.get('Volumes') or []),
                'Build files': sum(b.get('Size') or 0 for b in found.get('BuildCache') or [] if not b.get('Shared'))}

    def clean_up(self) -> str:
        """Remove image layers and build files that nothing uses. Images with a name stay. Says how much room it gave."""
        if not self.client:
            raise RuntimeError("Docker isn't running")
        freed = (self.client.images.prune(filters={'dangling': True}).get('SpaceReclaimed') or 0) \
            + (self.client.api.prune_builds().get('SpaceReclaimed') or 0)
        logger.info(f"Cleaned up Docker: {freed} bytes")
        return f"Docker cleaned up, {freed / 1e9:.1f} GB freed" if freed >= 5e7 else "There was nothing to clean up"

    def get_container_logs(self, container_id: str, tail: int = 50) -> str:
        """The last lines, or what went wrong."""
        if not self.client:
            return ""
        try:
            return self.client.containers.get(container_id).logs(tail=tail).decode('utf-8', errors='replace')
        except Exception as e:
            return f"Error getting logs: {e}"
