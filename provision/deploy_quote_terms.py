"""Publish only the quote-terms extension, preserving every other byte of the live service."""
import ast
import base64
import copy
import gzip
import hashlib
import json
import pathlib
import subprocess
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
EXTENSION = "zz_quote_terms.py"
APP = ("https://management.azure.com/subscriptions/01d3d379-0e92-403b-a98c-b1504b4fbe9d"
       "/resourceGroups/rg-lamdemo-integration/providers/Microsoft.App/containerApps/lamdemo-lamint-rypr5v")
API = "?api-version=2024-03-01"


def patch_extension(code, source):
    compile(source, EXTENSION, "exec")
    tree = ast.parse(code)
    assignments = [node for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "_EXT_SRC" for target in node.targets)]
    if len(assignments) != 1:
        raise RuntimeError("Expected exactly one embedded extension bundle; live code was not changed.")
    node = assignments[0]
    original = ast.literal_eval(node.value)
    if not isinstance(original, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in original.items()):
        raise RuntimeError("Unrecognized live extension bundle.")
    updated = {**original, EXTENSION: source}
    lines = code.splitlines(keepends=True)
    if node.col_offset or code.splitlines()[node.end_lineno - 1][node.end_col_offset:].strip():
        raise RuntimeError("The live extension assignment is not isolated.")
    result = "".join(lines[:node.lineno - 1]) + "_EXT_SRC = " + repr(updated) + "\n" + "".join(lines[node.end_lineno:])
    compile(result, "lam_integration.py", "exec")
    for name in original:
        if name != EXTENSION and updated[name] != original[name]:
            raise RuntimeError(f"Unrelated live extension changed: {name}")
    return result, len(original)


def az_json(*args):
    result = subprocess.run(["az", *args, "-o", "json"], capture_output=True, text=True, check=True,
                            shell=__import__("sys").platform == "win32")
    return json.loads(result.stdout)


def arm(token, method, url, body=None):
    request = urllib.request.Request(url, method=method,
                                     headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
            return json.loads(data) if data else {}
    except urllib.error.HTTPError as error:
        raise RuntimeError(f"Azure {method} failed with HTTP {error.code}; no credentials were logged.") from None


def verify_quote_event(api):
    import provision_integration as integration
    step_id = integration.gid("step", "quote-terms")
    endpoint = integration.gid("serviceendpoint", integration.ENDPOINT_NAME)
    step = api.call("GET", f"sdkmessageprocessingsteps({step_id})?"
                    "$select=filteringattributes,mode,stage,_eventhandler_value", solution=False)
    attrs = {value.strip() for value in (step.get("filteringattributes") or "").split(",")}
    if (attrs != {"paymenttermscode", "lam_isprimary", "opportunityid"} or step.get("mode") != 1
            or step.get("stage") != 40 or step.get("_eventhandler_value") != endpoint):
        raise RuntimeError("The quote event is not registered correctly. Run provision_integration.ensure_step "
                           "as an existing authorized Dynamics administrator; no permissions are granted by this publisher.")


def main():
    import provision_schema as schema
    verify_quote_event(schema.Api("https://forge-lam.crm.dynamics.com", False))
    token = az_json("account", "get-access-token", "--resource", "https://management.azure.com/")["accessToken"]
    original = arm(token, "GET", APP + API)
    props = original["properties"]
    if props["latestRevisionName"] != props["latestReadyRevisionName"]:
        raise RuntimeError("Another integration deployment is in progress.")
    configuration = props["configuration"]
    traffic = configuration.get("ingress", {}).get("traffic", [])
    if configuration.get("activeRevisionsMode") != "Single" and not any(
            route.get("latestRevision") and route.get("weight") == 100 for route in traffic):
        raise RuntimeError("Traffic is pinned to a revision; refusing to change the live routing policy.")
    secrets = arm(token, "POST", APP + "/listSecrets" + API, {})["value"]
    values = {secret["name"]: secret.get("value") for secret in secrets}
    env = props["template"]["containers"][0]["env"]
    names = ["APP_CODE", "APP_CODE_2", "APP_CODE_3", "APP_CODE_4", "APP_CODE_5"]
    refs = {entry["name"]: entry["secretRef"] for entry in env if entry["name"] in names}
    if set(refs) != set(names) or any(not values.get(refs[name]) for name in names):
        raise RuntimeError("The current code package could not be read completely.")
    code = gzip.decompress(base64.b64decode("".join(values[refs[name]] for name in names))).decode()
    if not any(isinstance(node, ast.FunctionDef) and node.name == "_serialize_deal_action"
               for node in ast.parse(code).body):
        raise RuntimeError("The live service lacks the shared approval lock required by this rule.")
    source = (ROOT / "integration" / "ext" / EXTENSION).read_text(encoding="utf-8")
    patched, count = patch_extension(code, source)
    digest = hashlib.sha256(patched.encode()).hexdigest()
    packed = base64.b64encode(gzip.compress(patched.encode(), mtime=0)).decode()
    size = (len(packed) + len(names) - 1) // len(names)
    if size > 120000:
        raise RuntimeError("Patched code exceeds the existing package limits.")
    configuration = copy.deepcopy(props["configuration"])
    configuration["secrets"] = copy.deepcopy(secrets)
    template = copy.deepcopy(props["template"])
    template["revisionSuffix"] = "qt" + digest[:12]
    secret_names = {secret["name"] for secret in secrets}
    for index, name in enumerate(names):
        secret_name = f"qt-{digest[:12]}-{index + 1}"
        value = packed[index * size:(index + 1) * size]
        if secret_name in secret_names:
            if values.get(secret_name) != value:
                raise RuntimeError("Existing patch secret has different content.")
        else:
            configuration["secrets"].append({"name": secret_name, "value": value})
        entry = next(item for item in template["containers"][0]["env"] if item["name"] == name)
        entry.clear()
        entry.update(name=name, secretRef=secret_name)
    latest = arm(token, "GET", APP + API)
    if latest["properties"] != props:
        raise RuntimeError("Live app changed during preflight; refusing to overwrite another deployment.")
    if patched != code:
        arm(token, "PATCH", APP + API, {"properties": {"configuration": configuration, "template": template}})
    expected = (props["latestReadyRevisionName"] if patched == code
                else original["name"] + "--" + template["revisionSuffix"])
    for _ in range(90):
        current = arm(token, "GET", APP + API)["properties"]
        if current.get("provisioningState") == "Failed":
            raise RuntimeError("Quote-rule revision failed to provision; inspect Azure before retrying.")
        if current.get("latestReadyRevisionName") == expected:
            break
        time.sleep(10)
    else:
        raise RuntimeError("Timed out waiting for the quote-rule revision.")
    with urllib.request.urlopen("https://" + current["configuration"]["ingress"]["fqdn"] + "/health", timeout=60) as response:
        if json.load(response).get("status") != "ok":
            raise RuntimeError("Integration health check failed.")
    print(json.dumps({"revision": expected, "codeSha256": digest, "preservedExtensions": count,
                      "previousCodeSha256": hashlib.sha256(code.encode()).hexdigest()}))

if __name__ == "__main__":
    main()
