"""Optional SDK retrieval. No import-time network or implicit execution."""
def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if not args.execute:
        print('Plan: avwx.Metar("CYYT") and avwx.Taf("CYYT"); inspect upstream and metadata')
        return
    import avwx
    for cls in (avwx.Metar,avwx.Taf):
        report=cls('CYYT')
        report.update()
        print(report.raw)
if __name__=='__main__':
    main()
