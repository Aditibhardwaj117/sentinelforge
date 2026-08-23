import pytest
mcp=pytest.importorskip('mcp')
def test_mcp_sdk_available():
    from app.mcp.server import mcp as server
    assert server is not None
