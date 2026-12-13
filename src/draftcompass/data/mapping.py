"""Approved source columns and canonical stat codes."""

# Source column, canonical code, label, unit
PLAYER_STATS = (
    ("completions", "pass_cmp", "Completions", "count"),
    ("attempts", "pass_att", "Pass attempts", "count"),
    ("passing_yards", "pass_yd", "Pass yards", "yards"),
    ("passing_tds", "pass_td", "Pass TD", "count"),
    ("passing_interceptions", "pass_int", "Pass INT", "count"),
    ("carries", "rush_att", "Carries", "count"),
    ("rushing_yards", "rush_yd", "Rush yards", "yards"),
    ("rushing_tds", "rush_td", "Rush TD", "count"),
    ("targets", "targets", "Targets", "count"),
    ("receptions", "rec", "Catches", "count"),
    ("receiving_yards", "rec_yd", "Rec. yards", "yards"),
    ("receiving_tds", "rec_td", "Rec. TD", "count"),
    ("passing_2pt_conversions", "pass_2pt", "Pass 2-pt", "count"),
    ("rushing_2pt_conversions", "rush_2pt", "Rush 2-pt", "count"),
    ("receiving_2pt_conversions", "rec_2pt", "Rec. 2-pt", "count"),
    ("fumbles_lost_total", "fumbles_lost", "Fumbles lost", "count"),
    ("fg_made", "fg_made", "Field goals made", "count"),
    ("fg_missed", "fg_missed", "Field goals missed", "count"),
    ("pat_made", "pat_made", "Extra points made", "count"),
    ("pat_missed", "pat_missed", "Extra points missed", "count"),
)

TEAM_STATS = (
    ("def_sacks", "def_sack", "Sacks", "count"),
    ("def_interceptions", "def_int", "Interceptions", "count"),
    ("fumble_recovery_opp", "def_fum_rec", "Fumble recoveries", "count"),
    ("def_tds", "def_td", "Defensive TD", "count"),
    ("special_teams_tds", "st_td", "Special-teams TD", "count"),
    ("def_safeties", "def_safety", "Safeties", "count"),
    ("def_fg_blocks", "def_fg_block", "Blocked field goals", "count"),
    ("def_punt_blocks", "def_punt_block", "Blocked punts", "count"),
    ("def_pat_blocks", "def_pat_block", "Blocked extra points", "count"),
    ("fg_made", "team_fg_made", "Field goals made", "count"),
    ("fg_missed", "team_fg_missed", "Field goals missed", "count"),
    ("pat_made", "team_pat_made", "Extra points made", "count"),
    ("pat_missed", "team_pat_missed", "Extra points missed", "count"),
    ("pts_allowed", "pts_allowed", "Points allowed", "points"),
)
