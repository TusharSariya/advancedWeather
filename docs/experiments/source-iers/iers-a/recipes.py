def read_local(path, kind):
    from pathlib import Path
    file = Path(path)
    if not file.is_file():
        raise ValueError('local file required')
    from astropy.utils import iers
    iers.conf.auto_download = False
    readers = {'A': iers.IERS_A.open, 'B': iers.IERS_B.open, 'leap': iers.LeapSeconds.open}
    return readers[kind](str(file))
