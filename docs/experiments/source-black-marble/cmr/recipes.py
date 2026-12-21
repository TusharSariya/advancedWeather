"""Offline-default SDK query arguments. Calling search explicitly uses network."""
def arguments():
    return dict(short_name='VNP46A2', temporal=('2027-01-09','2027-01-10'), bounding_box=(-53.55,47.42,-52.71,47.56))
def search():
    import earthaccess
    return earthaccess.search_data(**arguments())
if __name__ == '__main__':
    assert arguments()['short_name']=='VNP46A2'
    print(arguments())
