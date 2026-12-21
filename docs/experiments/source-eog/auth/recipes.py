"""Offline form recipe. EOG documents requests.post(url, data=form).
No credentials are read and no HTTP request is performed.
"""
def form():
    return dict(client_id='REDACTED',client_secret='REDACTED',username='REDACTED',password='REDACTED',grant_type='password')
if __name__=='__main__':
    assert form()['grant_type']=='password'
    print('Offline token form verified')
