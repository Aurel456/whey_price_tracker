from urllib.error import HTTPError

import check_merchants as probe


def test_read_only_probe_stops_on_403_and_continues(monkeypatch, capsys):
    requests = []

    def refuse(url, use_curl):
        requests.append(url)
        raise HTTPError(url, 403, "Forbidden", {}, None)

    monkeypatch.setattr(probe.prices, "fetch", refuse)
    monkeypatch.setattr(probe.prices.core, "append_rows", lambda *_: 1 / 0)
    assert probe.main() == 1
    assert len(requests) == 4
    assert capsys.readouterr().out.count("HTTP 403") == 4
