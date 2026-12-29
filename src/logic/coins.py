"""
The coins people follow, by the name CoinGecko knows them by, and what to call them.
"""

USUAL = ('bitcoin', 'ethereum', 'solana')        # When nobody chose
MOST = 3                                         # What fits on Markets, next to the euro
RATE = 'eurusd'                                  # The quote that isn't a coin
RATE_NAME = "Euro in dollars"

NAMES = {
    'bitcoin': ("Bitcoin", "BTC"), 'ethereum': ("Ethereum", "ETH"), 'solana': ("Solana", "SOL"), 'ripple': ("XRP", "XRP"),
    'binancecoin': ("BNB", "BNB"), 'cardano': ("Cardano", "ADA"), 'dogecoin': ("Dogecoin", "DOGE"), 'polkadot': ("Polkadot", "DOT"),
    'chainlink': ("Chainlink", "LINK"), 'litecoin': ("Litecoin", "LTC"), 'tron': ("Tron", "TRX"), 'stellar': ("Stellar", "XLM"),
    'monero': ("Monero", "XMR"), 'avalanche-2': ("Avalanche", "AVAX"), 'bitcoin-cash': ("Bitcoin Cash", "BCH"),
    'cosmos': ("Cosmos", "ATOM"), 'near': ("Near", "NEAR"), 'uniswap': ("Uniswap", "UNI"), 'aave': ("Aave", "AAVE"),
    'nexo': ("Nexo", "NEXO"), 'tether': ("Tether", "USDT"), 'usd-coin': ("USD Coin", "USDC"), 'sui': ("Sui", "SUI"),
    'algorand': ("Algorand", "ALGO"), 'hedera-hashgraph': ("Hedera", "HBAR"), 'the-open-network': ("Toncoin", "TON"),
}
_BY_WORD = {word.lower(): coin for coin, words in NAMES.items() for word in words}


def coin_id(text: str) -> str:
    """CoinGecko's name for what someone typed: “BTC” and “Bitcoin” are both bitcoin."""
    text = text.strip().lower()
    return _BY_WORD.get(text) or "-".join(text.split())


def coins(chosen=None) -> tuple[str, ...]:
    """The coins to show, at most MOST. chosen: what the config says; nothing gives the usual ones."""
    return tuple(dict.fromkeys(c for c in map(coin_id, chosen or []) if c))[:MOST] or USUAL


def name(key: str) -> str:
    """What to call a coin, or the euro."""
    if key == RATE:
        return RATE_NAME
    return NAMES[key][0] if key in NAMES else key.replace("-", " ").title()


def ticker(key: str) -> str:
    """Its short name on an exchange."""
    if key == RATE:
        return "EUR/USD"
    return NAMES[key][1] if key in NAMES else key.replace("-", " ").upper()


def quotes(data: dict) -> tuple[str, ...]:
    """Every quote of a snapshot of the DataWorker: its coins, then the euro."""
    return (*(data.get('coins') or USUAL), RATE)


def histories(data: dict) -> dict[str, list[float]]:
    """The chart of every quote, oldest first; an empty list when there is none yet."""
    rates = [h['rate'] for h in data.get('fx_history_api') or []] or data.get('eurusd_history') or []
    return {**{key: (data.get('coin_histories') or {}).get(key) or [] for key in quotes(data)}, RATE: rates}
