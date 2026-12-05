import urllib.request as u
def t(name, url):
    try:
        rq = u.Request(url, headers={'User-Agent': 'Mozilla/5.0', 'Referer': 'http://finance.sina.com.cn'})
        r = u.urlopen(rq, timeout=12).read().decode('gbk', 'ignore')
        print(name, 'OK', len(r), r[:60])
    except Exception as e:
        print(name, 'ERR', type(e).__name__)
t('SINA_HY', 'http://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php')
