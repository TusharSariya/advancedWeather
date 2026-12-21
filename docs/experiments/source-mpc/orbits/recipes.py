"""Offline native envelope reader. No requests at import or execution."""
def read(value):
    if not isinstance(value,list) or not value or not isinstance(value[0],dict):
        raise ValueError('invalid envelope')
    records=value[0]['mpc_orb']
    if not isinstance(records,list):raise ValueError('invalid orbit list')
    return records

def request_plan(designation):
    if not isinstance(designation,str) or not designation:raise ValueError('designation')
    return {'method':'GET','url':'https://data.minorplanetcenter.net/api/get-orb','json':{'desig':designation}}

if __name__=='__main__': print(request_plan('433'))
