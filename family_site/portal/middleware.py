class Headers:
    """The site loads nothing from anywhere else and is never shown inside another page."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        response.headers.setdefault('Cache-Control', 'no-store')
        return response
