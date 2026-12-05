import json, urllib.request as u
Q = chr(38)
def ind(code):
    m = chr(49) if code[0] in chr(53)+chr(54) else chr(48)
    url = chr(104)+chr(116)+chr(116)+chr(112)+chr(58)+chr(47)+chr(47)+chr(112)+chr(117)+chr(115)+chr(104)+chr(50)+chr(46)+chr(101)+chr(97)+chr(115)+chr(116)+chr(109)+chr(111)+chr(110)+chr(101)+chr(121)+chr(46)+chr(99)+chr(111)+chr(109)+chr(47)+chr(97)+chr(112)+chr(105)+chr(47)+chr(113)+chr(116)+chr(47)+chr(115)+chr(116)+chr(111)+chr(99)+chr(107)+chr(47)+chr(103)+chr(101)+chr(116)+chr(63)+chr(115)+chr(101)+chr(99)+chr(105)+chr(100)+chr(61)
    url = url + m + chr(46) + code + Q + chr(102)+chr(105)+chr(101)+chr(108)+chr(100)+chr(115)+chr(61)+chr(102)+chr(53)+chr(55)+chr(44)+chr(102)+chr(53)+chr(56)+chr(44)+chr(102)+chr(49)+chr(50)+chr(55)
    d = json.loads(u.urlopen(url, timeout=8).read().decode(chr(117)+chr(116)+chr(102)+chr(45)+chr(56))).get(chr(100)+chr(97)+chr(116)+chr(97)) or {}
    return d.get(chr(102)+chr(49)+chr(50)+chr(55)) or chr(63)
print(ind(chr(54)+chr(56)+chr(56)+chr(56)+chr(50)+chr(48)))
