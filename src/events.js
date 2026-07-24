const { parseEvent, parseTicks } = require("@laihoe/demoparser2")
const { Helpers } = require("../helpers")

const helpers = new Helpers()

const SCOREBOARD_FIELDS = ["4k_rounds_total", "ace_rounds_total", "deaths_total", "headshot_kills_total", "kills_total", "mvps", "score", "team_clan_name", "team_rounds_total"]

// Each entry is self-contained: `columns` is the CSV header, `extract(demo)`
// turns a loadDemo() result into an array of row objects keyed by those
// columns. Adding a new event means adding an entry here, not a new script.
const EVENTS = {
    game_header: {
        outputSuffix: "ph",
        seasonFile: "game_headers.csv",
        columns: helpers.gameHeader(),
        extract(demo){
            return [demo.header]
        }
    },

    player_death: {
        outputSuffix: "pd",
        seasonFile: "player_deaths.csv",
        columns: helpers.playerDeathsHeader(),
        extract(demo){
            const kills = parseEvent(demo.data, "player_death", ["active_weapon_name", "is_warmup_period", "total_rounds_played"])
            return kills.map(kill => ({ ...kill, map_name: demo.mapName }))
        }
    },

    scoreboard: {
        outputSuffix: "pt",
        seasonFile: "scoreboards.csv",
        columns: [...SCOREBOARD_FIELDS, "map_name"],
        extract(demo){
            const gameEndTick = Math.max(...parseEvent(demo.data, "round_end").map(x => x.tick))
            const rows = parseTicks(demo.data, SCOREBOARD_FIELDS, [gameEndTick])
            return rows.map(row => ({ ...row, map_name: demo.mapName }))
        }
    }
}

module.exports = { EVENTS, SCOREBOARD_FIELDS }
