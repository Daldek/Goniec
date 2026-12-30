# Servers

What Goniec takes from a server, and what an operator does so that a service appears in it.
The document is Nogat's
[AGI-6.7](https://github.com/Daldek/Nogat/blob/main/standards/AGENT_INTERFACE.md),
`nogat-server/1`
([schema](https://github.com/Daldek/Nogat/blob/main/schemas/exchange/server-1.schema.json)).

## For an operator

Run the services you want, in any set. Nothing is registered in Goniec and nothing in Goniec
names a server: give your users one address.

| You run | The address to give | In Goniec |
|---|---|---|
| Obserwator alone | that of its own server | stations, series, current measurements and their layers |
| Hydrograf alone | that of its own server | its map layers |
| both behind a front, such as [Latarnik](https://github.com/Daldek/Latarnik) | that of the front | both, a tab each |
| other tools beside them | the same | nothing of those tools, and no error |

A service appears once the document names it. An open panel reads the document again: every
10 minutes, each minute while something does not answer, and when a person opens the panel
after a longer time. Nobody has to update Goniec, add a connection or restart QGIS for it. A
new capability of a service that is already open shows at the next connection.

For a service to appear:

1. `GET <address>/api/v1/server` answers `nogat-server/1` with an entry for it. A tool's own
   server does so by itself; a front builds the entry from the tool's.
2. The entry's `api` has a major that Goniec speaks, below, and its base can be reached from
   the user's computer.
3. For map layers the entry names an `ogcapi`. With a front, its own entry (`latarnik`) names
   the one OGC API point over the collections of every tool, and Goniec reads them there.
4. The certificate is one that QGIS trusts. For a private service, the user adds a
   configuration of QGIS's authentication manager to the connection.

A document listed on a tool's own server for services elsewhere works too: Goniec shows
those services as well.

## What Goniec reads

| Field of an entry | Use |
|---|---|
| `tool` | which part of Goniec shows it: `obserwator`, `hydrograf`; another is left out |
| `api` | the base of the newest major that both speak |
| `version` | shown when there is no such major |
| `capabilities` | Obserwator's: `current`, `series`, `hec-table`, `hec-dss`. What is absent has no place in the panel; one Goniec does not know is left out |
| `ogcapi` | the landing page of the collections |
| `gui` | the service's page: a person's report goes to its `api/feedback`, as from the page itself; without one Goniec leads to its issues on GitHub. That of `hydrolog`: with one, the section „Download” of a gauge has the hand-off to Hydrolog |
| `instance.title` | the name of the tab and of the group of layers, else the tool's |
| `terms` | the terms of service to accept before the first request for data, for each service, and again for a new version |
| `attribution`, `terms_notice` | the strip at the bottom, and the terms' page |
| `state` | `unreachable`: the tab says that the service is unavailable |
| `pending` | Obserwator's: it still reads its data, and the tab opens when they are there |

The files of a station come from Obserwator's commands `series export`, `analyses list`,
`analyses export`, `analyses read` and `series handoff`, saved as the server sends them; of
the hand-off, the document in the answer. „What the fields are” needs `series columns`.

An entry that cannot be read is left out, the others stay. References may be relative to the
document. An entry is left out too when one of them has another scheme than `http` and
`https`, a user name or a password in it, or leads from a document at `https` to `http`: a
service behind a proxy that ends TLS must know its public address.

The pages of a collection of stations follow its `next` links, at the server that answered
and at most 100 of them. A file comes from the address asked: Goniec follows a redirect to
the same origin only, and takes neither an empty answer nor `text/html` for a file.

Of the collections of the OGC API:

| Tool | Collections | As |
|---|---|---|
| Obserwator | `stations-<provider>`, `latest-<provider>-<kind>` | features (OAPIF) |
| Hydrograf | `hydrograf-…`, in lower-case letters, digits and hyphens, with a tile set of `WebMercatorQuad` | vector tiles, or images for a map |

## Versions

| Tool | API major | Tested with |
|---|---|---|
| Obserwator | 1 | 3.13 to 3.20 |
| Hydrograf | 1 | 0.15 and 0.16 |

The major decides, not the version of the tool. A service with newer majors only asks the
user to update Goniec; one with older majors only says that its operator can update it. The
other services of the server work in either case.

## What a user gets

| Case | In Goniec |
|---|---|
| no service Goniec knows | „This server has no service that Goniec knows.” |
| a service in a break | its tab says so and opens by itself later; one already open stays as it is |
| the whole server in a break | what it served last, with the date |
| a service added | its tab appears; what is open stays |
| a service taken away | its tab goes; its layers stay in the project, each with a sign beside it in QGIS's list of layers |
| a project opened without its service | the layers and their styles stay. QGIS asks once about the layers of stations it cannot read: „Keep Unavailable Layers” keeps them. Saved and opened again with the service back, they work |
| the server's public name changes | nothing, while the address the user has still answers: saved layers stay those of this server and read their data at the old name. With a new address in the connection Goniec takes it for another server |
| layers of two operators in one project | a group for each, the second with its address in the name |

The panel shows one connection at a time, chosen in the settings; the layers of all of them
work side by side.
