""""""
from __future__ import annotations

import urllib.request

class RefuseRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):

        return None

def open_request(request: urllib.request.Request, *, timeout: float):
    return urllib.request.build_opener(RefuseRedirects()).open(request, timeout=timeout)
