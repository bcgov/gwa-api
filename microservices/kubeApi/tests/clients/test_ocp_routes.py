from unittest import mock
import pytest
import json
import traceback
from fastapi import HTTPException
from conftest import SAMPLE_CERT, SAMPLE_KEY

from clients.ocp_routes import apply_routes, delete_routes, \
    kubectl_apply, kubectl_delete, \
    prepare_mismatched_routes, prepare_route_last_version, prepare_apply_routes, \
    get_gwa_ocp_routes, is_in_select_tag_scope

class mock_popen_instance:
    # class decoded_response:
    #     def __init__ (self, output):
    #         self.output = output
    #     def decode(self, utf):
    #         return self.output

    def __init__ (self, output, returncode):
        self.output = output
        self.returncode = returncode
    def communicate(self):
        return self.output, None


def test_happy_kubectl_apply():
    
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance('some data', 0)

        kubectl_apply('/testfile')

def test_error_kubectl_apply():
    
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance('failed to do something', 127)

        with pytest.raises(HTTPException) as excinfo:
            kubectl_apply('/testfile')

        assert excinfo.value.detail == 'Failed to apply routes'

def test_happy_kubectl_delete():
    
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance('some data', 0)

        kubectl_delete('type', 'name')

def test_happy_apply_routes():
    
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance('some data', 0)

        apply_routes('/testfile')

def test_happy_delete_routes():
    
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance('some data', 0)

        delete_routes('/testfile')

def test_prepare_mismatched_routes():
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1"
                }
            }
        ]
    }
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance(json.dumps(existing_routes), 0)

        prepare_mismatched_routes('ns.NS', ['host1'], '/tmp')

def test_prepare_route_last_version():
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1",
                    "resourceVersion": "1"
                }
            }
        ]
    }
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance(json.dumps(existing_routes), 0)

        res_versions = prepare_route_last_version(None, 'ns.NS')
        assert json.dumps(res_versions) == '{"wild-asp-route-1": "1"}'


def test_prepare_apply_routes():
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1",
                    "resourceVersion": "1"
                }
            }
        ]
    }
    with mock.patch('clients.ocp_routes.read_and_indent') as read:
        read.return_value = "SSLCERT"
        with mock.patch("clients.ocp_routes.Popen") as popen:
            popen.return_value = mock_popen_instance(json.dumps(existing_routes), 0)

            ns = "NS1"
            select_tag = "ns.NS1"
            hosts = [ "host1.test.api.gov.bc.ca", "host2.test.api.gov.bc.ca" ]
            root_path = "/tmp"
            data_plane = "test-dp"
            ns_template_version = "v2"
            overrides = None
            host_count = prepare_apply_routes(ns, select_tag, hosts, root_path, data_plane, ns_template_version, overrides)
            assert host_count == 2

def test_prepare_apply_routes_certificates():
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1",
                    "resourceVersion": "1"
                }
            }
        ]
    }
    with mock.patch('clients.ocp_routes.read_and_indent') as read:
        read.return_value = "SSLCERT"
        with mock.patch("clients.ocp_routes.Popen") as popen:
            popen.return_value = mock_popen_instance(json.dumps(existing_routes), 0)

            ns = "NS1"
            select_tag = "ns.NS1"
            hosts = [ "host1.custom", "host2.custom" ]
            root_path = "/tmp"
            data_plane = "test-dp"
            ns_template_version = "v2"
            overrides = None
            certificates = [
                {
                    "id": "41d14845-669f-4dcd-aff2-926fb32a4b25",
                    "cert": SAMPLE_CERT,
                    "created_at": 1731713874,
                    "tags": [
                        "ns.ns1"
                    ],
                    "key": SAMPLE_KEY,
                    "snis": [ "host1.custom", "host2.custom" ]
                }
            ]
            host_count = prepare_apply_routes(ns, select_tag, hosts, root_path, data_plane, ns_template_version, overrides, certificates)
            assert host_count == 2

def test_prepare_apply_routes_missing_cert(caplog):
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1",
                    "resourceVersion": "1"
                }
            }
        ]
    }
    with mock.patch('clients.ocp_routes.read_and_indent') as read:
        read.return_value = "SSLCERT"
        with mock.patch("clients.ocp_routes.Popen") as popen:
            popen.return_value = mock_popen_instance(json.dumps(existing_routes), 0)

            ns = "NS1"
            select_tag = "ns.NS1"
            hosts = [ "host1.custom", "host2.custom" ]
            root_path = "/tmp"
            data_plane = "test-dp"
            ns_template_version = "v2"
            overrides = None
            certificates = []

            with pytest.raises(Exception, match="No cert found for host host1.custom"):
                prepare_apply_routes(ns, select_tag, hosts, root_path, data_plane, ns_template_version, overrides, certificates)
                     
def test_get_gwa_ocp_routes():
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1",
                    "resourceVersion": "1"
                }
            }
        ]
    }
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance(json.dumps(existing_routes), 0)

        routes = get_gwa_ocp_routes()
        assert json.dumps(routes) == json.dumps(existing_routes['items'])

def test_failed_get_gwa_ocp_routes():
    existing_routes = {
        "items": [
            {
                "metadata": {
                    "name": "wild-asp-route-1"
                }
            }
        ]
    }
    with mock.patch("clients.ocp_routes.Popen") as popen:
        popen.return_value = mock_popen_instance(json.dumps(existing_routes), -1)

        with pytest.raises(Exception) as excinfo:
            get_gwa_ocp_routes()
    
        assert excinfo.value.args[0] == 'Failed to get existing routes'


def _route(name, select_tag, ns="gw-abc"):
    return {
        "metadata": {
            "name": name,
            "labels": {
                "aps-namespace": ns,
                "aps-select-tag": select_tag
            }
        }
    }


def _popen_by_selector(by_selector):
    """Mock Popen that answers 'kubectl get <kind> -l <selector>' per selector."""
    calls = []

    def popen(args, stdout=None, stderr=None):
        selector = args[args.index("-l") + 1]
        calls.append(selector)
        return mock_popen_instance(json.dumps({"items": by_selector.get(selector, [])}), 0)
    return popen, calls


def _deleted_names(tmp_path):
    content = (tmp_path / "routes-deletions.yaml").read_text()
    return sorted(line.split("name:")[1].strip() for line in content.splitlines() if line.strip().startswith("name:"))


def test_prepare_mismatched_routes_unqualified_removes_qualified_routes(tmp_path):
    # APS-5213: gwa-api adds 'ns.gw-abc' to entities tagged 'ns.gw-abc.api',
    # so a sync with select tag 'ns.gw-abc' also removes them from Kong.
    # Their OCP routes must be pruned too.
    base = _route("wild-ns-gw-abc-keep.api.gov.bc.ca", "ns.gw-abc")
    base_gone = _route("wild-ns-gw-abc-gone.api.gov.bc.ca", "ns.gw-abc")
    qualified = _route("wild-ns-gw-abc-api-q.api.gov.bc.ca", "ns.gw-abc.api")
    qualified_same_host = _route("wild-ns-gw-abc-api-keep.api.gov.bc.ca", "ns.gw-abc.api")
    other_gateway = _route("wild-ns-gw-abcd-x.api.gov.bc.ca", "ns.gw-abcd", ns="gw-abc")

    popen, calls = _popen_by_selector({
        "aps-select-tag=ns.gw-abc": [base, base_gone],
        "aps-namespace=gw-abc": [base, base_gone, qualified, qualified_same_host, other_gateway],
    })
    with mock.patch("clients.ocp_routes.Popen", side_effect=popen):
        count = prepare_mismatched_routes('ns.gw-abc', ['keep.api.gov.bc.ca'], str(tmp_path))

    assert calls == ["aps-select-tag=ns.gw-abc", "aps-namespace=gw-abc"]
    assert count == 3
    assert _deleted_names(tmp_path) == [
        "wild-ns-gw-abc-api-keep.api.gov.bc.ca",
        "wild-ns-gw-abc-api-q.api.gov.bc.ca",
        "wild-ns-gw-abc-gone.api.gov.bc.ca",
    ]


def test_prepare_mismatched_routes_unqualified_no_hosts_removes_all(tmp_path):
    popen, calls = _popen_by_selector({
        "aps-namespace=gw-abc": [_route("wild-ns-gw-abc-api-q.api.gov.bc.ca", "ns.gw-abc.api")],
    })
    with mock.patch("clients.ocp_routes.Popen", side_effect=popen):
        count = prepare_mismatched_routes('ns.gw-abc', [], str(tmp_path))

    assert count == 1
    assert _deleted_names(tmp_path) == ["wild-ns-gw-abc-api-q.api.gov.bc.ca"]


def test_prepare_mismatched_routes_qualified_stays_exact(tmp_path):
    popen, calls = _popen_by_selector({
        "aps-select-tag=ns.gw-abc.api": [
            _route("wild-ns-gw-abc-api-keep.api.gov.bc.ca", "ns.gw-abc.api"),
            _route("wild-ns-gw-abc-api-gone.api.gov.bc.ca", "ns.gw-abc.api"),
        ],
        "aps-namespace=gw-abc": [_route("wild-ns-gw-abc-other.api.gov.bc.ca", "ns.gw-abc")],
    })
    with mock.patch("clients.ocp_routes.Popen", side_effect=popen):
        count = prepare_mismatched_routes('ns.gw-abc.api', ['keep.api.gov.bc.ca'], str(tmp_path))

    assert calls == ["aps-select-tag=ns.gw-abc.api"]
    assert count == 1
    assert _deleted_names(tmp_path) == ["wild-ns-gw-abc-api-gone.api.gov.bc.ca"]


@pytest.mark.parametrize("select_tag,resource_tag,expected", [
    ("ns.gw-abc", "ns.gw-abc", True),
    ("ns.gw-abc", "ns.gw-abc.api", True),
    ("ns.gw-abc", "ns.gw-abcd", False),
    ("ns.gw-abc", "ns.gw-abcd.api", False),
    ("ns.gw-abc", None, False),
    ("ns.gw-abc.api", "ns.gw-abc.api", True),
    ("ns.gw-abc.api", "ns.gw-abc", False),
    ("ns.gw-abc.api", "ns.gw-abc.other", False),
])
def test_is_in_select_tag_scope(select_tag, resource_tag, expected):
    assert is_in_select_tag_scope(select_tag, resource_tag) is expected
