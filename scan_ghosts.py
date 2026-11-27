import os, sys, collections
sys.path.insert(0, r'E:\Github\zwift-offline')
sys.path.insert(0, r'E:\Github\zwift-offline\protobuf')
import udp_node_msgs_pb2

ROOT = r'E:\Github\zwift-offline-bots\storage\bots\ghosts'

def course(s): return (s.f19 & 0xff0000) >> 16
def road(s): return (s.aux3 >> 8) & 0xffff

stats = collections.Counter()
per_world = collections.Counter()
bad = []
for root, dirs, files in os.walk(ROOT):
    for f in files:
        if not f.endswith('.bin'):
            continue
        p = os.path.join(root, f)
        g = udp_node_msgs_pb2.Ghost()
        try:
            with open(p, 'rb') as fd:
                g.ParseFromString(fd.read())
        except Exception as e:
            bad.append((p, str(e))); continue
        if not g.states:
            bad.append((p, 'no states')); continue
        c = course(g.states[0]); r = road(g.states[0])
        stats[(c, r)] += 1
        per_world[c] += 1

print('total files:', sum(per_world.values()))
print('per world:')
for c in sorted(per_world):
    print('  world %s: %s files' % (c, per_world[c]))
print('per (world,road):')
for k in sorted(stats):
    print('  ', k, stats[k])
print('bad:', len(bad))
for b in bad[:10]:
    print('  ', b)
g = udp_node_msgs_pb2.Ghost()
with open(os.path.join(ROOT, '13', os.listdir(os.path.join(ROOT, '13'))[0], os.listdir(os.path.join(ROOT,'13',os.listdir(os.path.join(ROOT,'13'))[0]))[0]), 'rb') as fd:
    g.ParseFromString(fd.read())
print('sample states:', len(g.states))
print(g.states[0])
