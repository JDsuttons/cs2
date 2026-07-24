const fs = require("fs")
const path = require("path")
const { demoDir: defaultDemoDir, outputDir: defaultOutputDir } = require("../env")
const { Helpers } = require("../helpers")
const { loadDemo: defaultLoadDemo } = require("./loadDemo")
const { EVENTS: defaultEvents } = require("./events")

const helpers = new Helpers()

function listDemoFiles(dir = defaultDemoDir){
    return fs.readdirSync(dir)
        .filter(name => name.toLowerCase().endsWith(".dem"))
        .sort()
}

// Processes every demo in `dir`, appending each event's rows (tagged with a
// demo_id) into one season-wide CSV per event. A single malformed demo is
// logged and skipped rather than aborting the whole run.
//
// `loadDemo`/`events` are injectable (default to the real implementations)
// so tests can exercise the aggregation and error-resilience logic without
// needing a real multi-hundred-MB demo file on disk.
function runBatch({ demoDir = defaultDemoDir, outputDir = defaultOutputDir, onProgress = () => {}, loadDemo = defaultLoadDemo, events = defaultEvents } = {}){
    const demoFiles = listDemoFiles(demoDir)
    const rowsByEvent = Object.fromEntries(Object.keys(events).map(key => [key, []]))
    const failures = []

    for (const fileName of demoFiles) {
        const demoId = fileName.replace(/\.dem$/i, "")

        try {
            const demo = loadDemo(path.join(demoDir, fileName))
            for (const [key, event] of Object.entries(events)) {
                for (const row of event.extract(demo)) {
                    rowsByEvent[key].push({ demo_id: demoId, ...row })
                }
            }
            onProgress({ fileName, ok: true })
        } catch (err) {
            failures.push({ fileName, error: err.message })
            onProgress({ fileName, ok: false, error: err.message })
        }
    }

    const outputs = {}
    for (const [key, event] of Object.entries(events)) {
        const columns = ["demo_id", ...event.columns]
        const rows = rowsByEvent[key]
        const csvContent = columns.join(",") + "\n" + rows.map(row => helpers.buildRow(columns, row)).join("\n")
        const outFile = path.join(outputDir, event.seasonFile)

        helpers.writeCsv(outFile, csvContent)
        outputs[key] = { outFile, rows: rows.length }
    }

    return { total: demoFiles.length, succeeded: demoFiles.length - failures.length, failures, outputs }
}

if (require.main === module) {
    const summary = runBatch({
        onProgress: ({ fileName, ok, error }) => console.log(ok ? `ok    ${fileName}` : `FAIL  ${fileName} — ${error}`)
    })

    for (const [key, { outFile, rows }] of Object.entries(summary.outputs)) {
        console.log(`${key}: wrote ${rows} row(s) to ${outFile}`)
    }

    console.log(
        `\n${summary.succeeded}/${summary.total} demos processed` +
        (summary.failures.length ? `, ${summary.failures.length} failed: ${summary.failures.map(f => f.fileName).join(", ")}` : "")
    )
}

module.exports = { runBatch, listDemoFiles }
