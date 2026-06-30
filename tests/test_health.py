import pytest
from django.test import Client


@pytest.mark.django_db
def test_livez_returns_ok():
    client = Client()
    resp = client.get('/livez')
    assert resp.status_code == 200
    assert resp.json() == {'status': 'ok'}


@pytest.mark.django_db
def test_readyz_returns_ok_when_db_up():
    client = Client()
    resp = client.get('/readyz')
    assert resp.status_code == 200
    assert resp.json()['checks']['db'] == 'ok'


@pytest.mark.django_db
def test_request_id_echoed():
    client = Client()
    resp = client.get('/livez', HTTP_X_REQUEST_ID='abc-123')
    assert resp['X-Request-ID'] == 'abc-123'


@pytest.mark.django_db
def test_request_id_minted_when_missing():
    client = Client()
    resp = client.get('/livez')
    assert resp['X-Request-ID']
    assert resp['X-Request-ID'] != '-'
