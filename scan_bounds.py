import os, sys, collections
sys.path.insert(0, r'E:\Github\zwift-offline\protobuf')
import udp_node_msgs_pb2
ROOT = r'E:\Github\zwift-offline-bots\storage\bots\ghosts'
def course(s): return (s.f19 & 0xff0000) >> 16
box = {}
for root, dirs, files in os.walk(ROOT):
    for f in files:
        if not f.endswith('.bin'): continue
        g = udp_node_msgs_pb2.Ghost()
        with open(os.path.join(root, f), 'rb') as fd: g.ParseFromString(fd.read())
        c = course(g.states[0])
        b = box.setdefault(c, [1e18, -1e18, 1e18, -1e18, 1e18, -1e18])
        for s in g.states:
            b[0]=min(b[0], s.x); b[1]=max(b[1], s.x)
            b[2]=min(b[2], s.z); b[3]=max(b[3], s.z)
            b[4]=min(b[4], s.y_altitude); b[5]=max(b[5], s.y_altitude)
for c in sorted(box):
    v = box[c]
    print('world %2d x[%9.1f,%9.1f] z[%9.1f,%9.1f] y[%9.1f,%9.1f]' % (c, v[0], v[1], v[2], v[3], v[4], v[5]))
