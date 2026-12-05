import urllib.request as u
def t(name, url, enc):
    try:
        r = u.urlopen(url, timeout=10).read().decode(enc)
        print(name, 'OK', len(r), r[:50].replace(chr(10), ' '))
    except Exception as e:
        print(name, 'ERR', type(e).__name__)
t('TENCENT', 'http://qt.gtimg.cn/q=sh600519', 'gbk')
t('SINA', 'http://hq.sinajs.cn/list=sh600519', 'gbk')
