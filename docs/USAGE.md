# Usage

## Connections

The panel lists „Latarnik”, the public front of the Nogat tools, and the connections you
add. „Add…” takes:

| Field | Value |
|---|---|
| Name | any name no other connection has |
| Address | the server's address, such as `http://127.0.0.1:8001` for a server on your computer; the path `/api/v1/server` is added when it is missing |
| Authentication | a configuration of QGIS's authentication manager, for a server that asks for one |

Goniec keeps no password: QGIS's authentication manager does. The authentication is sent
to the connection's own address only (its scheme, host and port), not to the addresses the
server names for its services. For a private service at another address, add a connection
to that address.

The public front opens later; until then use your own server or another address.

## The terms of service

A server open to others names its terms of service. Goniec shows them with the sources of
the data before it asks for any data, and again when their version changes. A tool's own
server, such as one on your computer, has none.

## What the panel shows

The panel has a tab for each service of the server that Goniec knows. Instead of the tab's
content it says when a service is unavailable, or speaks a version of its API that Goniec
does not know.

The strip at the bottom names the sources of what you see. „Sources and terms” shows them
with the terms of the providers; „Terms of service” opens those of the server.

## Requests

Goniec sends `GET` requests only, through QGIS's network settings (its proxy, its timeout
and its disk cache). An answer still fresh comes from the cache; another is asked for again
with its `ETag`. Answers come in Polish when QGIS is in Polish, else in English.

## Tested with

QGIS 3.44 and 4.4 on Linux. Windows and macOS are untested.
