def test_packages_import():
    import agent
    import claims_mcp

    assert claims_mcp.__doc__ and agent.__doc__
