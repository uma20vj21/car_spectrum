"""Shared access to state and the view; no hidden method forwarding."""


class BaseController:
    def __init__(self, app):
        self.app = app
        self.state = app.state

    @property
    def view(self):
        return self.app.view

    @property
    def root(self):
        return self.app.root
