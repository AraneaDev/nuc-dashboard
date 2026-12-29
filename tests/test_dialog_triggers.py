

from ui.board import SystemPage
from ui.dialogs.system import SystemDetailDialog


def test_system_detail_dialog_trigger(qapp):
    """Tapping the processor figure on the System page asks for the detail dialog."""
    page = SystemPage()
    page.update_data({
        'cpu': 50,
        'ram': {'total': 8*1024**3, 'available': 4*1024**3, 'percent': 50},
        'disk': {'percent': 30},
    })

    called_data = []
    page.system_detail_requested.connect(called_data.append)

    page.cpu.clicked.emit()

    assert len(called_data) == 1
    assert called_data[0]['cpu'] == 50

def test_system_detail_dialog_instantiation(qapp):
    """Test that SystemDetailDialog can be instantiated without errors."""
    data = {
        'cpu': 50,
        'ram': {'total': 8*1024**3, 'available': 4*1024**3, 'percent': 50},
        'disk': {'percent': 30},
        'uptime': 3600,
        'load_avg': (1.0, 0.5, 0.2),
        'extended': {
            'cpu_count_logical': 8,
            'cpu_count_physical': 4,
            'cpu_freq': {'current': 2400, 'max': 3200},
            'cpu_per_core': [10, 20, 30, 40, 50, 60, 70, 80],
            'swap': {'total': 2*1024**3, 'used': 1*1024**3, 'percent': 50}
        }
    }

    dialog = SystemDetailDialog(data)
    assert dialog is not None
    assert dialog.title_label.text() == "System details"
