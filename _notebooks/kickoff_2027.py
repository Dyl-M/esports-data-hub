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
    from edh.brackets.bracket import fetch_bracket, results
    from edh.predictions import constants, freeze, history, lineups, series

    return (
        constants,
        dt,
        exceptions,
        fetch_bracket,
        freeze,
        go,
        history,
        json,
        lineups,
        lpdb,
        mo,
        paths,
        results,
        series,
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
    team against the whole field; the forecasts are then scored at the end on the series the Kick-Off played. Each
    team's path through the bracket is drawn on the predicted bracket cards (`_scripts/kickoff_cards_2027.py`).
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
    frozen_files = {
        'First freeze (Nov 23)': 'frozen.json',
        'Adjusted': 'frozen_adjusted.json',
        'Adjusted, Opens left out': 'frozen_adjusted_no_opens.json',
    }
    frozen_file = mo.ui.dropdown(options=frozen_files, value='Adjusted', label='Frozen file')
    mo.output.replace(frozen_file)
    return frozen_file, frozen_files


@app.cell
def _(constants, freeze, frozen_file, json, mo, paths):
    _folder = paths.DATA_DIR / constants.PREDICTIONS_FOLDER
    kickoff_folder = _folder / 'kickoff_2027'
    _path = kickoff_folder / frozen_file.value
    mo.stop(not _path.exists(), mo.md(f'No frozen file at `{_path}`: run `python -m _scripts.freeze_kickoff_2027`.'))
    renamed = {'NOT': 'Team Vision'}  # teams renamed since the freeze, read under their current name
    frozen = freeze.rename(json.loads(_path.read_text(encoding='utf-8')), renamed)
    # Blend weights from the saved tuning of the file's picks (none for the first freeze: its tuning had no blend)
    tunings = [
        json.loads(_saved.read_text(encoding='utf-8'))
        for _saved in sorted(_folder.glob(f'*/{constants.FORECAST_JSON}'))
    ]
    weights = freeze.blend_weights(frozen, tunings)
    tasks = [(pick['model'], pick['identity']) for pick in frozen['picks'] if pick['model'] != 'uniform']
    tasks += [(constants.MODEL_BLEND, identity) for identity in weights]
    mo.md(
        f"Frozen at **{frozen['frozen_at']}**, history through **{frozen['history_through']}**, forecast for "
        f"**{frozen['forecast_day']}**: {len(frozen['teams'])} teams, {len(frozen['pairs'])} pairs."
    )
    return frozen, kickoff_folder, renamed, tasks, tunings, weights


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
    starting value more than on results. A **▲** marks a team whose roster (two of its players together, at least)
    played series of the 2027 season before the freeze, any event of the history (the number in brackets): the four
    Open winners (Geekay Esports, M80, PCS Stride, and NOT, renamed Team Vision since) through their Opens, Geekay
    Esports, Gentle Mates, Karmine Corp and Team Vitality through the Coupe de France Slash 2026, M80's players through
    college events too.

    **Read the Open winners with care.** Most partnered teams haven't played since the 2026 Worlds, and the only link
    between the two pools this season is the Coupe de France Slash 2026 (Geekay Esports against three French partnered
    teams), so the Opens' regional fields stand almost apart, and the models count each Open win at face value. With
    Elo on players and best of 5, the same rosters rated just before the Opens (September 21) ranked Geekay Esports
    14th (49%), NOT 16th (44%), PCS Stride 21st (32%) and M80 11th (54%); their Open runs lifted them to 3rd, 6th,
    11th and 7th, while the partnered teams kept their order. Whether that lift was earned or inflated is what the
    scoring at the end tells, from the Open winners' series against the partnered teams.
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
    freeze,
    frozen,
    lpdb,
    mo,
    results,
):
    try:
        with lpdb.open_client(max_retries=0) as _client:
            _matches = fetch_bracket(_client, constants.WIKI, frozen['event'])
            qualifiers = freeze.event_qualifiers(_client, frozen['event'])
    except exceptions.EsportsDataHubError as _error:
        _matches, qualifiers = [], {}
        mo.output.replace(mo.md(f'The results could not be read from Liquipedia: {_error}'))
    played = results(_matches)  # the matches played, by match id
    mo.stop(not played)
    return played, qualifiers


@app.cell
def _(mo, played):
    mo.md(f"""
    ## Scored: what the Kick-Off said

    The forecasts frozen before the Kick-Off, scored on its **{len(played)} series** read from Liquipedia (walkovers
    left out), for every frozen file, model and identity. Each series is scored at its own length (a 3-2 was a best of
    5, a 4-1 a best of 7) with the series log loss: lower is better, and **uniform** odds, a coin flip for every game,
    give 0.693, the bar every model must clear. Accuracy is the share of series whose favorite won.

    The series are split by **pool**, each team's qualifier on Liquipedia: between two partnered teams, between two
    Open winners, and across the two. The across series are the test of the Open winners' lift, since only the Coupe
    de France Slash linked the two pools before the Kick-Off: the last two columns compare the series the Open winners
    were forecast to win against the partnered teams (the sum of their chances) with the series they won. Far fewer
    wins than forecast means their Open runs lifted their ratings too high; the adjusted files and the one leaving the
    Opens out show how much the inflation fixes changed that.
    """)
    return


@app.cell
def _(
    constants,
    freeze,
    frozen_files,
    json,
    kickoff_folder,
    mo,
    model_names,
    played,
    qualifiers,
    renamed,
    tunings,
):
    # The rulebook's Invited Teams: the partnered teams, and the Open winners
    open_winners = {team for team, qualifier in qualifiers.items() if qualifier != 'Partner Program'}
    _outside, _across, _inside = constants.POOL_GROUPS

    def _chances(content, model, identity, blends):
        """The frozen per-game chances of a model or blend, and identity."""
        if model == constants.MODEL_BLEND:
            return freeze.blend_chances(content, identity, blends[identity])
        return freeze.game_chances(content, model, identity)

    def _row(label, model, identity, chances):
        """A frozen file's scores for a model or blend, and identity, and the Open winners' lift."""
        scored = freeze.frozen_series(chances, played)
        groups = freeze.pool_scores(scored, open_winners)
        lift = freeze.pool_lift(scored, open_winners)
        return lift, groups, {
            'File': label,
            'Model': model_names[model],
            'Identity': '' if model == constants.MODEL_UNIFORM else identity,
            'Log loss': round(groups['all'].log_loss, 4),
            'Accuracy': round(groups['all'].accuracy, 3),
            'Partnered teams': round(groups[_outside].log_loss, 4) if _outside in groups else None,
            'Open winners': round(groups[_inside].log_loss, 4) if _inside in groups else None,
            'Across': round(groups[_across].log_loss, 4) if _across in groups else None,
            'Open wins forecast': round(lift.expected, 2),
            'Open wins': lift.won,
        }

    _scored = []
    for _label, _name in frozen_files.items():
        _path = kickoff_folder / _name
        if not _path.exists():
            continue
        _content = freeze.rename(json.loads(_path.read_text(encoding='utf-8')), renamed)
        _blends = freeze.blend_weights(_content, tunings)
        _tasks = [(constants.MODEL_UNIFORM, constants.IDENTITY_PLAYERS)]  # the same odds for every identity
        _tasks += [
            (pick['model'], pick['identity']) for pick in _content['picks'] if pick['model'] != constants.MODEL_UNIFORM
        ]
        _tasks += [(constants.MODEL_BLEND, identity) for identity in _blends]
        _scored += [
            _row(_label, model, identity, _chances(_content, model, identity, _blends)) for model, identity in _tasks
        ]
    mo.stop(not _scored, mo.md('No frozen file to score.'))
    _lift, _groups, _ = _scored[0]  # the same series and wins in every row
    _count = {name: _groups[name].matches if name in _groups else 0 for name in constants.POOL_GROUPS}
    _spread: float = (_lift.series / 4) ** 0.5  # the wins' standard deviation at most (every chance at 1/2)
    mo.output.replace(
        mo.vstack([
            mo.md(
                f"Open winners: {', '.join(sorted(open_winners))}. Series: **{_count[_outside]}** between partnered "
                f"teams, **{_count[_across]}** across, **{_count[_inside]}** between Open winners (too few to read its "
                f"column). Against the partnered teams the Open winners won **{_lift.won}** of {_lift.series}; over "
                f"{_lift.series} series, chance alone moves the wins by up to {_spread:.1f} (one "
                'standard deviation at most), so only a wider gap says the forecast was off.'
            ),
            mo.ui.table([row for _, _, row in _scored], selection=None, page_size=50),
        ])
    )
    return


if __name__ == "__main__":
    app.run()
