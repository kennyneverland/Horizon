import io, sys
import xml.etree.ElementTree as ET
sys.path.insert(0, ".")
t = ET.parse("log/_xfull.xml")
r = t.getroot()
tot = fail = err = skip = 0
n = 0
for ts in r.iter("testsuite"):
    tot += int(ts.get("tests") or 0)
    fail += int(ts.get("failures") or 0)
    err += int(ts.get("errors") or 0)
    skip += int(ts.get("skipped") or 0)
    n += 1
print("testsuite 节点数=%d 合计 tests=%d failures=%d errors=%d skipped=%d"
      % (n, tot, fail, err, skip))
