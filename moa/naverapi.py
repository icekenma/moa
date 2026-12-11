"""네이버 검색 API 부르기(v7.33).

2026년 네이버가 검색 API(뉴스·지역·검색어 트렌드)를 NAVER Developers에서 NAVER API HUB(네이버 클라우드 플랫폼)로 옮겼다.
새 키(API HUB Application의 Client ID·Secret)는 새 주소·새 헤더로, 예전 키는 예전 주소로 부른다.
어느 키인지 모르니 API HUB를 먼저 해 보고, 인증 오류(401·403)면 예전 주소로 한 번 더 해 본다. 되는 쪽을 기억한다.
"""
import requests

HUB = "https://naverapihub.apigw.ntruss.com"
OLD = "https://openapi.naver.com"
PATHS = {"news": ("/search/v1/news", "/v1/search/news.json"),
         "local": ("/search/v1/local", "/v1/search/local.json"),
         "trend": ("/search-trend/v1/search", "/v1/datalab/search")}
_works = {}          # client_id → "hub" | "old"


def _http(method, url, **kw):
    kw.setdefault("timeout", 10)
    return requests.request(method, url, **kw)


def _headers(where, cid, sec):
    if where == "hub":
        return {"X-NCP-APIGW-API-KEY-ID": cid, "X-NCP-APIGW-API-KEY": sec}
    return {"X-Naver-Client-Id": cid, "X-Naver-Client-Secret": sec}


def call(kind, cid, sec, params=None, body=None, http=None):
    """kind: news·local·trend. 응답(response)을 돌려준다. 둘 다 인증 오류면 마지막 응답을 돌려준다."""
    http = http or _http
    order = ["old", "hub"] if _works.get(cid) == "old" else ["hub", "old"]
    last, err = None, None
    for where in order:
        url = (HUB if where == "hub" else OLD) + PATHS[kind][0 if where == "hub" else 1]
        h = _headers(where, cid, sec)
        try:
            if body is not None:
                r = http("POST", url, json=body, headers=dict(h, **{"Content-Type": "application/json"}))
            else:
                r = http("GET", url, params=params or {}, headers=h)
        except Exception as e:      # noqa: BLE001
            err = e
            continue
        if getattr(r, "status_code", 200) in (401, 403):
            last = r
            continue
        _works[cid] = where
        return r
    if last is not None:
        return last
    raise err or RuntimeError("네이버 검색 API를 부르지 못했어요")


def where(cid):
    return _works.get(cid)
