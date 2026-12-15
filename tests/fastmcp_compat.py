import uvicorn
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings


class _S:
    def __init__(self, name):
        self.m = FastMCP(name, stateless_http=True, json_response=True,
                         transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

    def tool(self):
        return self.m.tool()

    def run_http(self, port):
        uvicorn.run(self.m.streamable_http_app(), host="127.0.0.1", port=port, log_level="warning")


def make_server(name):
    return _S(name)
