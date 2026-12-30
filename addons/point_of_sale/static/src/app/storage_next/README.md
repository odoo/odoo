# storage_next: the new local storage architecture of the PoS

The PoS keeps its data in the browser to start fast and to sell offline. The legacy
implementation mirrors the in-memory models into IndexedDB (`models/utils/indexed_db.js`,
the `…IndexedDB` methods of `plugins/pos_data_plugin.js`). This folder holds its
replacement, written from scratch: SQLite Wasm on the Origin Private File System, run by a
dedicated worker.

Both architectures live side by side while the new one is built. The system parameter
`point_of_sale.storage_engine` (`legacy` by default, or `new`; `?pos_storage=` in the URL
for development) picks one of them, see `engine.js`. The new architecture was built flow by
flow; in `new` mode, every flow of the legacy storage now goes through it.

This folder is temporary as a whole: once the new architecture replaces the legacy one,
its files move to the usual folders of the PoS, and the switch (`engine.js`,
`switch.js`) is removed along with the legacy storage.

## Layout

```
point_of_sale/
├── static/lib/sqlite-wasm/     SQLite Wasm 3.54.1-build1, official build, unmodified:
│   ├── index.mjs                 the JavaScript bindings (finds sqlite3.wasm next to it)
│   ├── sqlite3.wasm              SQLite compiled to WebAssembly
│   └── LICENSE.md
│
└── static/src/app/storage_next/
    ├── engine.js          which engine runs: legacy or new
    ├── switch.js          the only file that knows both engines: routes the data plugin to
    │                      the new architecture in "new" mode
    │
    ├── missing_links.js   in debug mode, warns when a link points to a product that is in the
    │                      local database but not in memory
    │
    ├── protocol/          shared by the page and the worker. Imports nothing out of this
    │   │                  folder: the page loads it as an Odoo module, the worker as a
    │   │                  native ES module
    │   ├── catalog.js         the models of the catalog, in the order they are downloaded
    │   ├── columns.js         the column of the values the server adds out of the fields
    │   ├── endpoint.js        one side of the dialogue: requests, replies, events
    │   └── errors.js          StorageError, and its form across postMessage
    ├── client/            page side:
    │   ├── storage_client.js  starts the worker, waits until it is ready, sends requests
    │   └── register_storage.js  starts the storage of the register when the PoS loads
    │                          ("new" mode), says in a notification when it cannot
    ├── check/             the diagnostic page /pos/storage/check (native module, removed
    │   │                  from the PoS bundle): can this browser run the local storage,
    │   │                  which registers keep their database on this device (reset)
    │   └── check.js
    ├── flows/             page side, one file per flow:
    │   ├── boot.js            server data kept locally: read back at each start (also
    │   │                      offline), the server only sends what changed, and the
    │   │                      records changed in memory (bus, RPC responses) are written
    │   │                      again
    │   ├── catalog.js         products of a category, listed by the worker page by page; those
    │   │                      missing in memory are loaded before they are shown
    │   ├── download.js        the catalog the worker keeps whole: starts its check with the
    │   │                      server, brings what changed in memory.
    │   ├── orders.js          granular and atomic writes of the orders
    │   ├── outbox.js          durable queue of the operations to send to the server
    │   ├── search.js          product and customer search, by the worker in the
    │   │                      full-text indexes; the screen shows what it showed until
    │   │                      the worker answers; customers found are loaded from the
    │   │                      local database, as those of the list without a word, page
    │   │                      by page
    │   └── records.js         records missing from memory, also those of a scanned
    │                          barcode or of the orders the PoS starts with: read locally first, with what they need and the
    │                          pricelist rules of the products, then asked to the server
    └── worker/            runs in the dedicated worker only, as native ES modules
        │                  (removed from the PoS bundle, `// @odoo-module ignore`):
        ├── db_worker.js       entry point; checks that the browser has synchronous OPFS
        │                      access, opens the database, answers the requests
        ├── sqlite.js          opening the database on OPFS ("opfs-sahpool" VFS)
        ├── schema.js          schema version, our own tables, and the tables of the Odoo
        │                      models, built from their fields
        ├── catalog.js         products of each category (table of links, kept up to date at
        │                      each write), listed and sorted as the product screen does
        ├── download.js        the whole catalog, kept in the local database: compared with the
        │                      inventory of the server, downloaded by packets; what left it
        │                      is withdrawn, then deleted once no order uses it
        ├── server.js          the calls of the worker to the Odoo server
        ├── search.js          full-text index of the products and customers (FTS5,
        │                      trigram): the text the PoS searches, computed from the
        │                      tables at each write; searched as the PoS finds and sorts
        │                      in memory
        └── records.js         writes records into those tables: what changed, in one
                               transaction; reads them back, all, some, or only which
                               ones it keeps
```

Folders are created with their first real file; a file of this tree not written yet is
marked "to come".

## Loading

The worker and SQLite are not part of any asset bundle: `index.mjs` finds `sqlite3.wasm`
through `import.meta.url`, which a bundle would break. They are served as plain files under
`/pos/storage/` by a route that only knows a fixed list of files:

```
page /pos/ui/<config>
  └─ new Worker("/pos/storage/worker/db_worker.js?db=<db>&config=<id>",
               { type: "module" })
       ├─ import "../protocol/endpoint.js"   → /pos/storage/protocol/endpoint.js
       ├─ import "../web/normalize.js"       → /pos/storage/web/normalize.js (of @web)
       └─ import "../lib/index.mjs"          → /pos/storage/lib/index.mjs
            └─ fetch "sqlite3.wasm"          → /pos/storage/lib/sqlite3.wasm (application/wasm)
```

Everything is under `/pos/`, the scope of the PoS service worker: it keeps a copy of each
file, so the worker also starts offline. As the page that installs the service worker is not
controlled by it, the page also gives it the list of these files to keep (`odoo.storage_files`,
from `STORAGE_FILES` in `controllers/storage.py`, which a test checks against the files the
route serves), as the PoS does for its bundle: the worker starts offline from the first load
of a register on. A worker served from `/web/assets/` or from a
module's `/static/` would be out of that scope.

`/pos/storage/check` runs the same worker on a test pool of its own (`?check=1`), without any
PoS session nor asset bundle: it tells whether a browser can run the new architecture, e.g.
before installing a register, lists the registers that keep their database on the device,
and resets one of them.

## Schema

The local database is a copy of the server, except what waits to be sent to it.

- The table of an Odoo model has one column per field, built from the fields the server
  announces, as the ORM does: a new field adds its column, a field gone leaves its column
  unused. A change of the Odoo models never needs a migration.
- Our own tables (`meta`, the outbox, the full-text tables of the search, the products of
  each category) are described at the current `SCHEMA_VERSION` of `worker/schema.js`. Any
  change of them bumps it.
- There are no migration scripts: at another version (older or newer), the copy of the
  server is dropped and created again, and the PoS reloads it from the server. What waits to
  be sent is always kept: the tables keyed by uuid, i.e. the records created by the register
  (orders, lines, payments...) and the outbox. Their shape never changes: the tables of the
  orders only gain columns, the outbox keeps the calls in the format of the server.

## Rules

1. Nothing in this folder imports the legacy storage: not `models/utils/indexed_db.js`,
   not the `…IndexedDB` methods of the data plugin, not `databaseTable` of
   `data_service_options.js`. Only `switch.js` knows both engines.
2. `worker/` never touches the DOM nor Owl. It talks to the page through `protocol/` only.
3. Flows talk to the worker through `client/` only: no `postMessage` anywhere else.
4. One flow, one file in `flows/`.
5. In `new` mode, IndexedDB is never opened: the two engines never share data.

Unit tests live in `static/tests/unit/storage_next/`, with the same layout.
