#!/usr/bin/env python3
import os
import requests
import hashlib
import random
import urllib.parse
import json
import sys
import re

ROUTER_URL = os.getenv("ROUTER_URL", "http://192.168.1.1")
USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36"
USERNAME = "User"
PASSWORD = os.getenv("ROUTER_PASSWORD")
UINTMAX = 4294967295

if not PASSWORD:
    print("Error: ROUTER_PASSWORD environment variable is required")
    print("Usage: ROUTER_PASSWORD=your_password python3 reboot_router.py")
    sys.exit(1)

session = requests.Session()
session.headers.update(
    {
        "User-Agent": USER_AGENT,
        "Origin": ROUTER_URL,
    }
)


def hex_md5(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def generate_auth_key(ha1, request_id, cnonce):
    return hex_md5(f"{ha1}:{request_id}:{cnonce}:JSON:/cgi/json-req")


def detect_version_path():
    print("Detecting router version path...")
    try:
        response = session.get(f"{ROUTER_URL}/", allow_redirects=False)

        location = response.headers.get("Location", "")
        if location:
            match = re.search(r"/(\d+\.\d+\.\d+\.\d+)/", location)
            if match:
                version_path = match.group(1)
                print(f"Detected version path from redirect: /{version_path}")
                return version_path

        response = session.get(f"{ROUTER_URL}/", allow_redirects=True)
        match = re.search(r"/(\d+\.\d+\.\d+\.\d+)/", response.url)
        if match:
            version_path = match.group(1)
            print(f"Detected version path from final URL: /{version_path}")
            return version_path

        print("Could not detect version path, using default")
        return "7.5.7.1"
    except Exception as e:
        print(f"Error detecting version path: {e}, using default")
        return "7.5.7.1"


VERSION_PATH = detect_version_path()


def login():
    print("Logging in...")

    md5_pass = hex_md5(PASSWORD)
    print(f"MD5 of password: {md5_pass}")

    ha1 = hex_md5(f"{USERNAME}::{md5_pass}")
    print(f"HA1 (login): {ha1}")

    cnonce = str(random.randint(1, UINTMAX))
    auth_key = generate_auth_key(ha1, 0, cnonce)
    print(f"cnonce: {cnonce}")
    print(f"auth-key: {auth_key}")

    login_request = {
        "request": {
            "id": 0,
            "session-id": "0",
            "priority": True,
            "actions": [
                {
                    "id": 0,
                    "method": "logIn",
                    "parameters": {
                        "user": USERNAME,
                        "persistent": "true",
                        "session-options": {
                            "nss": [
                                {
                                    "name": "gtw",
                                    "uri": "http://sagemcom.com/gateway-data",
                                }
                            ],
                            "language": "ident",
                            "context-flags": {
                                "get-content-name": True,
                                "local-time": True,
                                "no-default": False,
                            },
                            "capability-depth": 1,
                            "capability-flags": {
                                "name": True,
                                "default-value": True,
                                "restriction": True,
                                "description": False,
                                "flags": True,
                                "type": True,
                            },
                            "time-format": "ISO_8601",
                            "depth": 2,
                            "max-add-events": 5,
                            "write-only-string": "_XMO_WRITE_ONLY_",
                            "undefined-write-only-string": "_XMO_UNDEFINED_WRITE_ONLY_",
                        },
                    },
                }
            ],
            "cnonce": int(cnonce),
            "auth-key": auth_key,
        }
    }

    body = f"req={urllib.parse.quote(json.dumps(login_request), safe='')}"

    try:
        response = session.post(
            f"{ROUTER_URL}/cgi/json-req",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": f"{ROUTER_URL}/{VERSION_PATH}/gui/tpl/src/home/login.html",
            },
        )
        response.raise_for_status()
        data = response.json()

        if "reply" in data and "actions" in data["reply"]:
            callbacks = data["reply"]["actions"][0].get("callbacks", [])
            if callbacks and "parameters" in callbacks[0]:
                session_id = callbacks[0]["parameters"]["id"]
                nonce = callbacks[0]["parameters"]["nonce"]
                print(f"Logged in. Session ID: {session_id}, Nonce: {nonce}")
                return session_id, nonce, md5_pass

        print("Login failed")
        print(f"Response: {data}")
        sys.exit(1)
    except Exception as e:
        print(f"Login error: {e}")
        sys.exit(1)


def reboot(session_id, nonce, md5_pass):
    print("Sending reboot request...")

    req_index = 1
    ha1 = hex_md5(f"{USERNAME}:{nonce}:{md5_pass}")
    print(f"HA1 (request): {ha1}")

    cnonce = str(random.randint(1, UINTMAX))
    auth_key = generate_auth_key(ha1, req_index, cnonce)
    print(f"Request ID: {req_index}")
    print(f"cnonce: {cnonce}")
    print(f"auth-key: {auth_key}")

    reboot_request = {
        "request": {
            "id": req_index,
            "session-id": session_id,
            "priority": False,
            "actions": [
                {
                    "id": 0,
                    "method": "reboot",
                    "xpath": "Device",
                    "parameters": {"source": "GUI"},
                }
            ],
            "cnonce": int(cnonce),
            "auth-key": auth_key,
        }
    }

    body = f"req={urllib.parse.quote(json.dumps(reboot_request), safe='')}"

    try:
        response = session.post(
            f"{ROUTER_URL}/cgi/json-req",
            data=body,
            headers={
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": f"{ROUTER_URL}/{VERSION_PATH}/gui/tpl/src/gateway/maintenance.html",
            },
            timeout=5,
        )

        print(f"Response status: {response.status_code}")
        print("Reboot request sent successfully!")
        print("The router will reboot in a few seconds...")

    except requests.exceptions.Timeout:
        print("Request timed out (router may be rebooting) - this is expected!")
        print("Reboot initiated successfully!")
    except Exception as e:
        print(f"Reboot error: {e}")


if __name__ == "__main__":
    session_id, nonce, md5_pass = login()
    reboot(session_id, nonce, md5_pass)
