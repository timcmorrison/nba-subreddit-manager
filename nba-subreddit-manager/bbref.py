"""Basketball-Reference utilities"""

import io
import re
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd
import requests

BASE_URL = 'https://www.basketball-reference.com'
TEAM_URL = BASE_URL + '/teams/{team}/YEAR.html'
SCHEDULE_URL = BASE_URL + '/teams/{team}/YEAR_games.html'
STANDINGS_URL = BASE_URL + '/leagues/NBA_YEAR_standings.html'

# Identify the bot to Basketball-Reference, and never wait forever on a
# request (GitHub Actions would otherwise hang until the job times out).
HEADERS = {
    'User-Agent': ('nba-subreddit-manager '
                   '(+https://github.com/timcmorrison/nba-subreddit-manager)')
}
TIMEOUT = 10

# The schedule shows this many games, starting this many games back.
GAMES_SHOWN = 10
PREVIOUS_GAMES = 3

# Basketball-Reference lists start times in Eastern time.
EASTERN = ZoneInfo('America/New_York')
# Team abbreviation -> (time zone, label shown in the schedule header).
TIME_ZONES = {
    **dict.fromkeys(['ATL', 'BOS', 'BRK', 'CHO', 'CLE', 'DET', 'IND', 'MIA',
                     'NYK', 'ORL', 'PHI', 'TOR', 'WAS'],
                    ('America/New_York', 'ET')),
    **dict.fromkeys(['CHI', 'DAL', 'HOU', 'MEM', 'MIL', 'MIN', 'NOP', 'OKC',
                     'SAS'],
                    ('America/Chicago', 'CT')),
    **dict.fromkeys(['DEN', 'UTA'], ('America/Denver', 'MT')),
    # Arizona doesn't observe daylight saving time.
    'PHO': ('America/Phoenix', 'MT'),
    **dict.fromkeys(['GSW', 'LAC', 'LAL', 'POR', 'SAC'],
                    ('America/Los_Angeles', 'PT')),
}


def get_roster(team_abbreviation):
    """Returns the team's roster.
    
    :param str team_abbreviation: The team abbreviation.
    """

    url = TEAM_URL.format(team=team_abbreviation)
    roster = get_season_tables(url)[0]
    # Only want number, name, and position (the first 3 columns) so it fits
    # in sidebar.
    roster = roster.iloc[:, :3]
    roster['No.'] = roster['No.'].fillna('')
    roster['No.'] = roster['No.'].astype(str).replace(r'\.0$', '', regex=True)
    # Basketball-Reference marks two-way contracts as "(TW)".
    roster['Player'] = roster['Player'].str.replace('(TW)', '(2-Way)',
                                                    regex=False)
    roster = roster.set_index('No.')
    return roster


def get_standings(conference, team_name):
    """Returns standings of team's conference.

    :param str conference: The team conference.

    :param str team_name: The team's nickname, e.g. "Spurs". Its row is
        bolded so it stands out.
    """

    if conference == "east":
        table_index = 0
    elif conference == "west":
        table_index = 1
    else:
        sys.exit(f"get_standings(): Unrecognized conference: '{conference}'")
    standings = get_season_tables(STANDINGS_URL)[table_index]
    # Drop unneeded columns (mostly due to sidebar width).
    standings = standings.drop(['W/L%', 'PS/G', 'PA/G', 'SRS'], axis=1)
    standings.columns = ['Team', 'W', 'L', 'GB']
    standings.index += 1
    standings.index.name = 'Seed'

    # Having the seed in parentheses is redundant, just use index.
    # It makes more sense to have seed to the left of the team name anyway.
    # Show nicknames only ("Spurs"), so the table fits the sidebar.
    standings['Team'] = [highlight(nickname(re.sub(r'\([^)]*\)', '', str(x))),
                                   team_name)
                         for x in standings['Team']]
    standings['GB'] = standings['GB'].fillna('')

    # Bold the rest of the team's row too (seed, W, L, GB), so the whole row
    # stands out and the sidebar CSS can tint it.
    is_team = standings['Team'].str.startswith('**')
    for column in ['W', 'L', 'GB']:
        standings[column] = [bold(value) if team_row else value
                             for value, team_row in zip(standings[column],
                                                        is_team)]
    standings.index = pd.Index([bold(seed) if team_row else seed
                                for seed, team_row in zip(standings.index,
                                                          is_team)],
                               name='Seed')
    return standings


def bold(value):
    """Returns the value as bold Markdown, or '' if it's empty.

    :param value: A table cell value, e.g. 19 or "1.5".
    """

    text = str(value)
    return f'**{text}**' if text else ''


def get_schedule(team_abbreviation):
    """ Returns the team's schedule.

    :param str team_abbreviation: The team abbreviation.
    """

    url = SCHEDULE_URL.format(team=team_abbreviation)
    schedule = get_season_tables(url)[0]
    # The schedule DataFrame columns are as follows:
    # [0] Game
    # [1] Date
    # [2] Start (ET)
    # [3] Blank column for spacing
    # [4] Box score link
    # [5] @
    # [6] Opponent
    # [7] W/L
    # [8] OT
    # [9] Team score
    # [10] Opponent score
    # [11] Win counter
    # [12] Loss counter
    # [13] Streak
    # [14] Attendance
    # [15] Length of game
    # [16] Notes

    # Table repeats the headings every 20 games, so get rid of those headings.
    schedule = schedule.drop(schedule[schedule['G'] == 'G'].index)
    schedule = schedule.reset_index(drop=True)
    index = get_game_index(schedule)
    schedule = schedule.iloc[index:index + GAMES_SHOWN]
    # Build a Reddit-ready table: Date | Opponent | Result, with start times
    # shown in the team's local time zone.
    time_zone, label = TIME_ZONES[team_abbreviation]
    games = [format_game(game, ZoneInfo(time_zone))
             for _, game in schedule.iterrows()]
    # Mark the next game (the first one without a score) so the sidebar CSS
    # can highlight it.
    unplayed = [i for i, score in enumerate(schedule.iloc[:, 9])
                if pd.isna(score)]
    if unplayed:
        games[unplayed[0]] = tuple(mark_next_game(cell)
                                   for cell in games[unplayed[0]])
    schedule = pd.DataFrame(games,
                            columns=['Date', 'Opponent', f'Result ({label})'])
    # Use the date as the first column (no game number), to leave more room
    # for the other columns in the sidebar.
    return schedule.set_index('Date')


def mark_next_game(cell):
    """Returns a schedule cell marked as the next game: bold and italic.

    :param str cell: Cell text, e.g. "@ Mavericks" or "*7:00 PM*".

    Bold alone is already used for W/L results, so the next game uses bold
    and italic together, which the sidebar CSS targets on its own.
    """

    return f"***{cell.strip('*')}***"


def format_game(game, time_zone):
    """Returns the (date, opponent, result) strings for one game.

    :param Series game: A row of the Basketball-Reference schedule.

    :param ZoneInfo time_zone: Time zone to show the start time in.

    Finished games show the result and score, e.g. "**W** 99–96". Upcoming
    games show the start time in italics instead, e.g. "*7:30 PM*", or
    "*TBD*" if it hasn't been announced.
    """

    date, start, home_away, opponent = game.iloc[1], game.iloc[2], \
        game.iloc[5], game.iloc[6]
    win_loss, team_score, opponent_score = game.iloc[7], game.iloc[9], \
        game.iloc[10]

    # Dates look like "Wed, Dec 3, 2026"; start times like "7:30p" (Eastern).
    day = datetime.strptime(date, '%a, %b %d, %Y')
    result = '*TBD*'
    if pd.notna(start):
        tip_off = datetime.strptime(f'{date} {start}m', '%a, %b %d, %Y %I:%M%p')
        tip_off = tip_off.replace(tzinfo=EASTERN).astimezone(time_zone)
        day = tip_off
        result = f"*{tip_off:%I:%M %p}*".replace('*0', '*')
    if pd.notna(team_score):
        result = f'**{win_loss}** {team_score}–{opponent_score}'

    date = f'{day:%a}, {day:%b} {day.day}'
    opponent = f"{'@' if home_away == '@' else 'vs.'} {nickname(opponent)}"
    return date, opponent, result


def highlight(team, team_name):
    """Returns the team's name in bold if it's the subreddit's team.

    :param str team: Nickname as shown in the standings, e.g. "Spurs*".

    :param str team_name: The subreddit's team, e.g. "Spurs".

    Basketball-Reference's "*" (clinched a playoff spot) is kept inside the
    bold, escaped so Markdown doesn't treat it as formatting.
    """

    if team.rstrip('*') != team_name:
        return team
    clinched = '\\*' if team.endswith('*') else ''
    return f'**{team_name}{clinched}**'


def nickname(team_name):
    """Returns a team's nickname, e.g. "Portland Trail Blazers" -> "Trail Blazers".

    :param str team_name: Full team name, as Basketball-Reference shows it.

    Keeps Basketball-Reference's "*" (clinched a playoff spot) if present.
    """

    name = team_name.strip()
    clinched = '*' if name.endswith('*') else ''
    name = name.rstrip('*').strip()
    # The only nickname that's more than one word.
    if name.endswith('Trail Blazers'):
        return 'Trail Blazers' + clinched
    return name.split()[-1] + clinched


def get_season_tables(url):
    """Returns the HTML tables on the current season's version of a page.

    :param str url: Page URL, with "YEAR" where the season year goes.

    The season year is either next year or this year, e.g. the 2013-2014
    season is 2014. So try next year first, and use this year only if next
    year's page doesn't exist yet (404, or no tables on it). Any other
    failure (timeout, rate limiting, server error) stops the run, so we never
    silently post last season's data.

    Each page is checked separately because some pages are updated earlier
    than others. E.g., the 2014 roster is available after the draft, but the
    2014 schedule might not be available yet.

    Each page is downloaded once and its tables reused, to stay well under
    Basketball-Reference's rate limit.
    """

    next_year = datetime.today().year + 1
    for year in (next_year, next_year - 1):
        page_url = url.replace("YEAR", str(year))
        response = fetch(page_url)
        if response.status_code == 404:
            continue
        if response.status_code != 200:
            sys.exit(f"get_season_tables(): '{page_url}' returned HTTP "
                     f"{response.status_code}")
        tables = read_tables(response.text)
        if tables:
            return tables
    sys.exit(f"get_season_tables(): no season found for '{url}'")


def fetch(url):
    """Returns the response for a GET request, exiting on network errors.

    :param str url: Page URL.
    """

    try:
        response = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as e:
        sys.exit(f"fetch(): couldn't reach '{url}': {e}")
    # Basketball-Reference pages are UTF-8, but the server doesn't say so,
    # and requests would then decode them as ISO-8859-1, garbling accented
    # names (García -> GarcÃ­a).
    response.encoding = 'utf-8'
    return response


def read_tables(html):
    """Returns the tables in an HTML page as DataFrames ([] if none).

    :param str html: Page HTML.
    """

    try:
        return pd.read_html(io.StringIO(html))
    except ValueError:
        # read_html raises ValueError("No tables found") for a page with no
        # tables, e.g. a schedule page that exists before games are announced.
        return []


def get_game_index(schedule):
    """Returns the index for the first game to be displayed on the schedule.
    
    :param DataFrame schedule: The schedule.

    Generally, we want to show the previous 3 games and their results, and
    the next 7 upcoming games, since upcoming games are what most people
    check the sidebar for.

    If at the beginning of the season, (i.e., there aren't 3 previous games)
    display the first 10 games.

    If at the end of the season, (i.e., there aren't 7 upcoming games) display
    the last 10 games.
    """

    # Don't assume 82 games: early in the season Basketball-Reference lists
    # only 80, because two NBA Cup games aren't scheduled yet.
    last_start = max(len(schedule) - GAMES_SHOWN, 0)
    unplayed = schedule[schedule['Tm'].isna()]
    if unplayed.empty:
        return last_start
    index = unplayed.index[0] - PREVIOUS_GAMES
    return min(max(index, 0), last_start)
