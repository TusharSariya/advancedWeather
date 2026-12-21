"""Opt-in local PBF reader. No retrieval or automatic execution."""
def read_ways(path):
    import osmium
    for item in osmium.FileProcessor(str(path)):
        if item.is_way():
            yield {'id':item.id,'version':item.version,'timestamp':str(item.timestamp),
                   'nodes':[node.ref for node in item.nodes],
                   'tags':{tag.k:tag.v for tag in item.tags}}
if __name__=='__main__':
    print('Call read_ways with an authorized retained local PBF. No file is read by default.')
