"""Basketball-Reference utilities"""

import io
import re
import sys
from datetime import datetime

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
    roster = roster.set_index('No.')
    return roster


def get_standings(conference):
    """Returns standings of team's conference.

    :param str conference: The team conference.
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
    standings['Team'] = [re.sub(r'\([^)]*\)', '',
                                str(x)) for x in standings['Team']]
    standings['GB'] = standings['GB'].fillna('')
    return standings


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
    schedule = schedule.iloc[index:index+10]
    # Now create the columns for the schedule table.
    # 1st column: Full date and start time.
    date = schedule.iloc[:, 1].str[:-6].apply(to_ordinal) + '; ' + \
        schedule.iloc[:, 2] + 'm'
    # 2nd column: Team (vs. OR @) Opponent.
    opponent = schedule.iloc[:, 5].fillna('vs.') + ' ' + schedule.iloc[:, 6]
    # 3rd column: Team score - Opponent score -- W/L.
    score = schedule.iloc[:, 9] + ' - ' + schedule.iloc[:, 10] + \
        ' **' + schedule.iloc[:, 7] + '**'
    # Build a new Reddit-ready table from those columns.
    schedule = pd.DataFrame({
        'G': schedule.iloc[:, 0],
        'Date & Time (ET)': date,
        'Opponent': opponent,
        'Score': score,
    }).fillna('')
    return schedule.set_index('G')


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
        return requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    except requests.RequestException as e:
        sys.exit(f"fetch(): couldn't reach '{url}': {e}")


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


def to_ordinal(date):
    """Returns the ordinal representation of the date.

    :param str date: The date to be converted.
    
    E.g. Janurary 1 -> January 1st.
    """
    day = int(date[-2:])
    ones_place = int(date[-1:])

    if 10 < day < 20:
        return date + 'th'
    
    if ones_place == 1:
        return date + 'st'
    elif ones_place == 2:
        return date + 'nd'
    elif ones_place == 3:
        return date + 'rd'
    else:
        return date + 'th'


def get_game_index(schedule):
    """Returns the index for the first game to be displayed on the schedule.
    
    :param DataFrame schedule: The schedule.

    Generally, we want to show the previous 5 games and their result, as well as
    the next 5 upcoming games.
    
    If at the beginning of the season, (i.e., there aren't 5 previous games)
    display the first 10 games.
    
    If at the end of the season, (i.e., there aren't 5 upcoming games) display
    the last 10 games.
    """

    nan_values = schedule[schedule['Tm'].isna()]
    if nan_values.empty:
        return 72
    index = nan_values.index[0] - 5
    if index <= 0:
        return 0
    if index >= 72:
        return 72
    return index
