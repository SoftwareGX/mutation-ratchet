def shipping(total: float) -> float:
    """Free from 50 euros."""
    if total >= 50:
        return 0.0
    return 4.9


def discount(total: float, regular: bool) -> float:
    """Regular customers get ten percent off."""
    if regular:
        return total * 0.9
    return total
