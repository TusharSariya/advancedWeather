"""Offline Collection 2 policy cases; no provider payload or observed evidence."""

def disposition(quality, snow, age, cloud):
    retained_age = age if 0 <= age <= 254 else None
    if quality != 0 or snow != 0 or cloud == 65535:
        return 'excluded-or-unknown', retained_age
    if ((cloud >> 6) & 3) != 0:
        return 'excluded-or-unknown', retained_age
    if retained_age is None:
        return 'unknown-age', None
    return 'candidate', retained_age


def check():
    assert disposition(0, 0, 17, 0) == ('candidate', 17)
    assert disposition(0, 0, 255, 0) == ('unknown-age', None)
    for quality in (1, 2, 3, 4, 5, 255):
        assert disposition(quality, 0, 17, 0)[0] == 'excluded-or-unknown'
    for snow in (1, 255):
        assert disposition(0, snow, 17, 0) == ('excluded-or-unknown', 17)
    for cloud in (64, 128, 192, 65535):
        assert disposition(0, 0, 17, cloud)[0] == 'excluded-or-unknown'
    assert disposition(0, 0, 254, 0)[1] == 254
    print('PASS: documentation-derived cases; native payload acceptance PENDING')


if __name__ == '__main__':
    check()
