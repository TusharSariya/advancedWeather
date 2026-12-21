"""Documentation recipe. No network or dependency import on default execution."""
QUERY = dict(short_name='MOD10C1', version='007', temporal=('2027-01-09','2027-01-10'), bounding_box=(-53.55,47.42,-52.71,47.56))

def search_with_client():
    """Explicit opt-in pseudocode, untested against provider."""
    import earthaccess
    return earthaccess.search_data(**QUERY)

if __name__ == '__main__':
    print(QUERY)
