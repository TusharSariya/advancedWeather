"""Opt-in SDK recipe. Import and default execution make no requests."""
import argparse
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--execute",action="store_true")
    p.add_argument("--dataset")
    p.add_argument("--variable")
    args=p.parse_args()
    if not args.execute:
        print("Plan: verify dataset and variable metadata, then use cdasws for a UTC subset")
        return
    if not args.dataset or not args.variable:
        p.error("Supply independently verified dataset and variable IDs")
    from cdasws import CdasWs
    from datetime import datetime, timezone
    status,data=CdasWs().get_data(args.dataset,
        datetime(2027,1,9,23,tzinfo=timezone.utc),
        datetime(2027,1,10,tzinfo=timezone.utc),[args.variable])
    print(status)
    # Inspect native attributes and retain receipt evidence before consuming data.
if __name__=="__main__":
    main()
