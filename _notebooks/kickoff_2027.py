import marimo

__generated_with = "0.25.2"
app = marimo.App(width="medium", app_title="Kick-Off 2027 forecasts")


@app.cell
def _():
    import datetime as dt
    import json

    import marimo as mo
    import plotly.graph_objects as go

    from edh import exceptions, lpdb, paths
    from edh.brackets.bracket import fetch_bracket, from_lpdb, round_of, teams
    from edh.brackets.simulate import simulate
    from edh.predictions import constants, freeze, history, lineups, series

    return (
        constants,
        dt,
        exceptions,
        fetch_bracket,
        freeze,
        from_lpdb,
        go,
        history,
        json,
        lineups,
        lpdb,
        mo,
        paths,
        round_of,
        series,
        simulate,
        teams,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # RLCS 2027 Kick-Off: the frozen forecasts

    Before the Kick-Off started (London, December 9 to 13), every pair of its 24 teams was forecast with each rating
    model and identity, and frozen in `_data/predictions/kickoff_2027/`: `frozen.json` (November 23), then, with the
    rating inflation adjustments (regions, roster continuity, qualifiers' weight), `frozen_adjusted.json` and
    `frozen_adjusted_no_opens.json` (the regional Opens left out of the history). Nothing here forecasts again; this
    notebook reads the file picked below, so what it shows is what the models said beforehand. The adjusted files
    also give each identity's **blend** of Elo, Glicko-2 and Bradley–Terry (their log-odds weighed, the weights
    fitted on RLCS 2026 and committed before the Kick-Off): the blend on players, the lowest log loss, is shown by
    default.

    The Kick-Off is a 24-team double elimination. Upper Bracket rounds 1 and 2, the Upper Bracket quarterfinals and
    Lower Bracket rounds 1 and 2 are best of 5, the rest best of 7 (rulebook of December 1). The forecasts give the
    chance to win **a game**; a series' chance follows from it, games taken as independent. The power ranking rates each
    team against the whole field; the bracket, now seeded on Liquipedia, is then simulated at the end: who meets whom,
    round by round.
    """)
    return


@app.cell
def _():
    # The outlook cards' graphite (same as the rating models notebook)
    theme = {
        'background': '#0e0e10',
        'surface': '#1b1b1f',
        'line': '#2c2c32',
        'text': '#f2f2f4',
        'muted': '#8e8e97',
        'heat': '#1f7fbf',
        'cold': '#c9a646',
    }
    model_names = {
        'uniform': 'Uniform',
        'elo': 'Elo',
        'glicko2': 'Glicko-2',
        'bradley_terry': 'Bradley–Terry',
        'blend': 'Blend',
    }
    layout = {
        'template': 'plotly_dark',
        'paper_bgcolor': theme['background'],
        'plot_bgcolor': theme['surface'],
        'font': {'family': 'JetBrains Mono, monospace', 'color': theme['text']},
        'margin': {'t': 60, 'l': 20, 'r': 20, 'b': 40},
    }
    return layout, model_names, theme


@app.cell
def _(mo):
    frozen_file = mo.ui.dropdown(
        options={
            'First freeze (Nov 23)': 'frozen.json',
            'Adjusted': 'frozen_adjusted.json',
            'Adjusted, Opens left out': 'frozen_adjusted_no_opens.json',
        },
        value='Adjusted',
        label='Frozen file',
    )
    mo.output.replace(frozen_file)
    return (frozen_file,)


@app.cell
def _(constants, freeze, frozen_file, json, mo, paths):
    _folder = paths.DATA_DIR / constants.PREDICTIONS_FOLDER
    _path = _folder / 'kickoff_2027' / frozen_file.value
    mo.stop(not _path.exists(), mo.md(f'No frozen file at `{_path}`: run `python -m _scripts.freeze_kickoff_2027`.'))
    frozen = json.loads(_path.read_text(encoding='utf-8'))
    # Blend weights from the saved tuning of the file's picks (none for the first freeze: its tuning had no blend)
    _tunings = [
        json.loads(_saved.read_text(encoding='utf-8'))
        for _saved in sorted(_folder.glob(f'*/{constants.FORECAST_JSON}'))
    ]
    weights = freeze.blend_weights(frozen, _tunings)
    tasks = [(pick['model'], pick['identity']) for pick in frozen['picks'] if pick['model'] != 'uniform']
    tasks += [(constants.MODEL_BLEND, identity) for identity in weights]
    mo.md(
        f"Frozen at **{frozen['frozen_at']}**, history through **{frozen['history_through']}**, forecast for "
        f"**{frozen['forecast_day']}**: {len(frozen['teams'])} teams, {len(frozen['pairs'])} pairs."
    )
    return frozen, tasks, weights


@app.cell
def _(dt, frozen, history, lineups):
    # Each roster's RLCS 2027 series before the freeze (at least two of its players together): the season's evidence
    _cutoff = dt.datetime.fromisoformat(frozen['frozen_at'])
    _rosters = {team['team']: set(team['roster']) for team in frozen['teams']}
    season_series = dict.fromkeys(_rosters, 0)
    for _match in history.read_history():
        if _match.played_at >= _cutoff or lineups.season_of(_match.played_at.date()) != 2027:
            continue
        for _opponent in _match.opponents:
            _pages = {player.page for player in _opponent.players}
            for _team, _roster in _rosters.items():
                if len(_roster & _pages) >= 2:
                    season_series[_team] += 1
    return (season_series,)


@app.cell
def _(mo, model_names, tasks):
    _options = {f'{model_names[model]} · {identity}': (model, identity) for model, identity in tasks}
    task = mo.ui.dropdown(
        options=_options,
        value='Blend · players' if 'Blend · players' in _options else 'Elo · players',  # the best tuning log loss
        label='Model',
    )
    best_of = mo.ui.radio(options={'Best of 5': 5, 'Best of 7': 7}, value='Best of 5', label='Series', inline=True)
    mo.output.replace(mo.hstack([task, best_of], justify='start', gap=2))
    return best_of, task


@app.cell
def _(best_of, constants, freeze, frozen, series, task, weights):
    def series_chances(model, identity, length):
        """Each team's series chance against every other team, and its per-game chances, for a model and identity."""
        wins_needed = length // 2 + 1
        if model == constants.MODEL_BLEND:
            pair_chances = freeze.blend_chances(frozen, identity, weights[identity])
        else:
            pair_chances = freeze.game_chances(frozen, model, identity)
        by_series = {team['team']: {} for team in frozen['teams']}
        by_game = {team['team']: {} for team in frozen['teams']}
        for (first, second), p in pair_chances.items():
            by_series[first][second] = series.series_probability(p, wins_needed)
            by_game[first][second] = p
        return by_series, by_game

    chances, games = series_chances(*task.value, best_of.value)
    ranking = sorted(chances, key=lambda team: -sum(chances[team].values()))
    never_rated = {team['team']: team['never_rated'][task.value[1]] for team in frozen['teams']}
    return chances, games, never_rated, ranking, series_chances


@app.cell
def _(best_of, mo, task):
    mo.md(f"""
    ## Power ranking

    Each team's mean chance to win a **best of {best_of.value}** against the other 23, with
    {task.selected_key}. A team at 50% is as strong as the average Kick-Off team; the field is strong, so the order
    matters more than the level. Hover a bar for the per-game chance. Gold bars are **cold starts**: the identity
    never rated the team or some of its players (a new name, a newcomer to the history), so its rating leans on the
    starting value more than on results. A **▲** marks a team that played RLCS 2027 series before the freeze (the
    number in brackets): the four Open winners, the only teams with results this season.

    **Read the Open winners with care.** The 20 partnered teams haven't played since the 2026 Worlds, so nothing this
    season connects them to the Opens' regional fields, and the models count each Open win at face value. With Elo on
    players and best of 5, the same rosters rated just before the Opens (September 21) ranked Geekay Esports 14th
    (49%), NOT 16th (44%), PCS Stride 21st (32%) and M80 11th (54%); their Open runs lifted them to 3rd, 6th, 11th
    and 7th, while the partnered teams kept their order. Whether that lift is earned or inflated is what the Kick-Off's
    results will tell: the scoring compares the Open winners' forecasts with the partnered teams'.
    """)
    return


@app.cell
def _(
    chances,
    games,
    go,
    layout,
    mo,
    never_rated,
    ranking,
    season_series,
    theme,
):
    _mean = {team: sum(chances[team].values()) / len(chances[team]) for team in ranking}
    _game = {team: sum(games[team].values()) / len(games[team]) for team in ranking}
    power = go.Figure(
        go.Bar(
            x=[_mean[team] for team in ranking],
            y=[
                f'{rank}. {team}' + (f' ▲ ({season_series[team]})' if season_series[team] else '')
                for rank, team in enumerate(ranking, start=1)
            ],
            orientation='h',
            marker={'color': [theme['cold'] if never_rated[team] else theme['heat'] for team in ranking]},
            text=[f'{_mean[team]:.0%}' for team in ranking],
            textposition='outside',
            customdata=[
                [_game[team], ', '.join(never_rated[team]) or 'none', season_series[team]] for team in ranking
            ],
            hovertemplate=(
                '%{y}<br>series: %{x:.1%} · game: %{customdata[0]:.1%}<br>never rated: %{customdata[1]}'
                '<br>RLCS 2027 series before the freeze: %{customdata[2]}<extra></extra>'
            ),
        )
    )
    power.add_vline(x=0.5, line={'dash': 'dash', 'color': theme['muted']})
    power.update_xaxes(range=[0, 1], tickformat='.0%', title_text='mean series chance against the field')
    power.update_layout(**layout, height=760, yaxis={'autorange': 'reversed'})
    mo.output.replace(power)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## Do the models agree?

    The rank of each team under every model and identity (1 = strongest), teams in the order of the ranking above.
    A row of similar numbers is a team every model reads the same way; a row that swings is one whose strength
    depends on how it is identified, usually a roster that changed (its name keeps the old results, its players
    bring their own).
    """)
    return


@app.cell
def _(
    best_of,
    go,
    layout,
    mo,
    model_names,
    ranking,
    series_chances,
    tasks,
    theme,
):
    _columns, _ranks = [], {team: [] for team in ranking}
    for _model, _identity in tasks:
        _chances, _ = series_chances(_model, _identity, best_of.value)
        _order = sorted(_chances, key=lambda team: -sum(_chances[team].values()))
        _columns.append(f'{model_names[_model]}<br>{_identity}')
        for _team in ranking:
            _ranks[_team].append(_order.index(_team) + 1)
    agreement = go.Figure(
        go.Heatmap(
            z=[_ranks[team] for team in ranking],
            x=_columns,
            y=ranking,
            text=[[str(rank) for rank in _ranks[team]] for team in ranking],
            texttemplate='%{text}',
            colorscale=[[0, theme['heat']], [1, theme['surface']]],
            showscale=False,
            xgap=2,
            ygap=2,
            hovertemplate='%{y} · %{x}: rank %{z}<extra></extra>',
        )
    )
    agreement.update_layout(**layout, height=760, yaxis={'autorange': 'reversed'})
    mo.output.replace(agreement)
    return


@app.cell
def _(best_of, mo):
    mo.md(f"""
    ## Head to head

    The chance that the team of the row wins a best of {best_of.value} against the team of the column, teams in the
    ranking's order: blue above 50%, gold below, the darker the closer to even. Hover a cell for both teams and the
    chance.
    """)
    return


@app.cell
def _(chances, go, layout, mo, ranking, theme):
    head_to_head = go.Figure(
        go.Heatmap(
            z=[[chances[row].get(column) for column in ranking] for row in ranking],
            x=ranking,
            y=ranking,
            colorscale=[[0, theme['cold']], [0.5, theme['surface']], [1, theme['heat']]],
            zmin=0,
            zmax=1,
            xgap=1,
            ygap=1,
            colorbar={'title': 'series<br>chance', 'tickformat': '.0%'},
            hovertemplate='%{y} vs %{x}: %{z:.1%}<extra></extra>',
        )
    )
    head_to_head.update_xaxes(tickangle=-45)
    head_to_head.update_layout(**layout, height=820, yaxis={'autorange': 'reversed'})
    mo.output.replace(head_to_head)
    return


@app.cell
def _(
    constants,
    exceptions,
    fetch_bracket,
    from_lpdb,
    frozen,
    lpdb,
    mo,
    teams,
):
    try:
        with lpdb.open_client(max_retries=0) as _client:
            kickoff = from_lpdb(fetch_bracket(_client, constants.WIKI, frozen['event']))
    except exceptions.EsportsDataHubError as _error:
        kickoff = ()
        mo.output.replace(mo.md(f'The bracket could not be read from Liquipedia: {_error}'))
    mo.stop(not kickoff)
    _seeded = set(teams(kickoff))
    _frozen = {team['team'] for team in frozen['teams']}
    mo.stop(_seeded != _frozen, mo.md(f'The bracket\'s teams differ from the frozen ones: {sorted(_seeded ^ _frozen)}'))
    return (kickoff,)


@app.cell
def _(mo, task):
    mo.md(f"""
    ## The bracket, simulated

    The bracket is read live from Liquipedia (seeds and the winners' paths), then played 20,000 times with
    {task.selected_key}: best of 5 up to the Upper Bracket quarterfinals and Lower Bracket round 2, best of 7 after.
    Each cell is a team's chance of finishing in that place; teams are ordered by their average place.

    **An assumption:** neither Liquipedia nor the rulebook records where losers drop. They follow the usual reversed
    cross, which keeps teams that just met apart: in Lower Bracket round 1, the loser of Upper Bracket round 2's k-th
    match meets the loser of round 1's k-th match from the end, and later drops enter in reverse order. A different
    mapping would move the middle places a little, the top ones barely.
    """)
    return


@app.cell
def _(games, go, kickoff, layout, mo, round_of, series, simulate, theme):
    # best of 5 (rulebook, Dec 1): Upper Bracket rounds 1-2 and quarterfinals, Lower Bracket rounds 1-2
    # as (lower, LPDB round)
    _bo5 = {(False, 'R01'), (False, 'R02'), (False, 'R04'), (True, 'R02'), (True, 'R03')}

    def _series_chance(first, second, match):
        best_of = 5 if (match.lower, round_of(match.match_id)) in _bo5 else 7
        return series.series_probability(games[first][second], best_of // 2 + 1)

    _shares = simulate(kickoff, _series_chance, samples=20_000)
    _labels = list(next(iter(_shares.values())))
    _middle = {label: sum(map(int, label.split('-'))) / len(label.split('-')) for label in _labels}
    _order = sorted(_shares, key=lambda team: sum(_shares[team][label] * _middle[label] for label in _labels))
    bracket_chart = go.Figure(
        go.Heatmap(
            z=[[_shares[team][label] for label in _labels] for team in _order],
            x=[f'{label}' for label in _labels],
            y=_order,
            text=[
                [f'{_shares[team][label]:.0%}' if _shares[team][label] >= 0.005 else '' for label in _labels]
                for team in _order
            ],
            texttemplate='%{text}',
            colorscale=[[0, theme['surface']], [1, theme['heat']]],
            zmin=0,
            zmax=1,
            xgap=2,
            ygap=2,
            colorbar={'title': 'chance', 'tickformat': '.0%'},
            hovertemplate='%{y} · place %{x}: %{z:.1%}<extra></extra>',
        )
    )
    bracket_chart.update_xaxes(title_text='final place', side='top')
    bracket_chart.update_layout(**layout, height=820, yaxis={'autorange': 'reversed'})
    mo.output.replace(bracket_chart)
    return


if __name__ == "__main__":
    app.run()
