import functools


def memoize(fn):
    """Cache results so repeated price lookups skip the computation."""
    results = {}

    @functools.wraps(fn)
    def wrapper(key, *args):
        if key not in results:
            results[key] = fn(key, *args)
        return results[key]

    return wrapper
