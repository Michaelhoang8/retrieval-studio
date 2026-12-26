def enrich(path, data, result):
    """Attach diagnostics without changing existing response fields."""
    tables, notes = ([], [])
    if tables or notes:
        result['capabilities'] = {'tables': tables, 'notes': notes}
    return result
