const fs = require("fs")
const path = require("path")

class Helpers{

    escapeCsvValue(value){
        const str = value === undefined || value === null ? "" : String(value)
        return /[",\n]/.test(str) ? `"${str.replace(/"/g, '""')}"` : str
    }

    toCsvRow(values){
        return values.map(v => this.escapeCsvValue(v)).join(",")
    }

    buildRow(header, data){
        return this.toCsvRow(header.map(key => data[key]))
    }

    readDemoFile(demoFile){
        if (!fs.existsSync(demoFile)) {
            throw new Error(`Demo file not found: ${demoFile}`)
        }
        return fs.readFileSync(demoFile)
    }

    writeCsv(filePath, content){
        fs.mkdirSync(path.dirname(filePath), { recursive: true })
        fs.writeFileSync(filePath, content)
    }

    playerDeathsHeader(){
       return ["assistedflash",
        "assister_active_weapon",
        "assister_is_warmup_period",
        "assister_name",
        "assister_steamid",
        "assister_total_rounds_played",
        "attacker_active_weapon_name",
        "attacker_is_warmup_period",
        "attacker_name",
        "attacker_steamid",
        "attacker_total_rounds_played",
        "attackerblind",
        "attackerinair",
        "distance",
        "dmg_armor",
        "dmg_health",
        "dominated",
        "event_name",
        "headshot",
        "hitgroup",
        "is_warmup_period",
        "noreplay",
        "noscope",
        "penetrated",
        "revenge",
        "thrusmoke",
        "tick",
        "total_rounds_played",
        "user_active_weapon_name",
        "user_is_warmup_period",
        "user_name",
        "user_steamid",
        "user_total_rounds_played",
        "weapon_killed_by",
        "weapon_fauxitemid",
        "weapon_itemid",
        "weapon_originalowner_xuid",
        "map_name"]
    }

    gameHeader(){
        return ["addons",
            "allow_clientside_entities",
            "allow_clientside_particles",
            "client_name",
            "demo_file_stamp",
            "demo_version_guid",
            "demo_version_name",
            "fullpackets_version",
            "game_directory",
            "map_name",
            "network_protocol",
            "server_name"]
    }
    
}

exports.Helpers = Helpers