// Runs requests through frontend/offline.js: node offline_run.js bundle.json requests.json
const fs = require("fs"), path = require("path");
const Offline = require(path.join(__dirname, "..", "frontend", "offline.js"));
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8"));
const app = Offline.engine(read(process.argv[2]));
process.stdout.write(JSON.stringify(read(process.argv[3]).map(([p, body]) => p === "look-up" ? app.lookUp(body).map((e) => e.word) : app.answer(p, body))));
