-- The estate console's Work board (QuantlayWorkV1): its tables and its rules, in the harness's Postgres.
--
-- Agents change it with work.apply_all over a direct connection (agent_harness.backend.board). The console
-- reaches it through NpgsqlRest, which serves the three functions commented with an HTTP line:
--
--   GET  /api/work                   work.board()                 the board, as the console reads it
--   POST /api/work/intents           work.intents(body, headers)  one change, by the person the proxy names
--   GET  /api/work/changes?since=N   work.changes(since, wait)    waits up to `wait` seconds for a change
--
-- The rules are the ops service's (quantlay-agent ops/work.py): the same intents, fields, replies and refusal
-- codes. A refusal raises SQLSTATE WK400, WK403, WK404 or WK409 (the HTTP status in its digits) with the
-- words as the message and the code (WORK_NOT_FOUND, ...) as the hint. A change locks the one work.meta row,
-- so changes are applied one at a time whoever makes them, and each that changes something bumps the
-- version and is logged.
--
-- The three endpoints run as the schema's owner (security definer), so the login NpgsqlRest connects with
-- needs nothing but EXECUTE on them (`Board.grant_api`): it can't read the tables or call anything else here.
-- Agents connect as the owner.
--
-- Safe to run again: tables are created if missing, functions replaced, the seed written once.

create schema if not exists work;

create table if not exists work.meta (
    id         int primary key default 1 check (id = 1),
    teams      jsonb not null,
    people     jsonb not null,
    agents     jsonb not null,
    next_id    int not null default 1,
    version    bigint not null default 0,
    updated_at timestamptz
);
create table if not exists work.projects (key text primary key, position int not null, data jsonb not null);
create table if not exists work.epics (key text primary key, position int not null, data jsonb not null);
create table if not exists work.issues (id int primary key, data jsonb not null);
create table if not exists work.log (
    version bigint primary key,
    at      timestamptz not null default now(),
    actor   text not null,
    intents jsonb not null,
    replies jsonb not null
);

-- the board before anything was added: the teams, the estate's projects, who can take work
do $seed$
begin
    if not exists (select 1 from work.meta) then
        insert into work.meta (teams, people, agents) values (
            '[{"key": "product", "label": "Product", "color": "#2a7f8c"},
              {"key": "ml", "label": "ML", "color": "#7a4e9b"},
              {"key": "web", "label": "Web", "color": "#2f5f8a"},
              {"key": "platform", "label": "Platform", "color": "#5b7f2a"},
              {"key": "ops", "label": "Ops crew", "color": "#9a7426"}]',
            '["Leo"]',
            '["estate-ops"]');
        insert into work.projects (key, position, data)
        select p->>'key', n, p from jsonb_array_elements('[
            {"key": "QL", "name": "Quantlay Sports", "color": "#9a4a26", "health": "New", "lead": "Leo", "namespace": "quantlay-lab"},
            {"key": "SB", "name": "StateBlock", "color": "#2f5f8a", "health": "New", "lead": "Leo"},
            {"key": "LR", "name": "Live résumé", "color": "#2a7f8c", "health": "New", "lead": "Leo", "namespace": "personal"},
            {"key": "ES", "name": "Estate", "color": "#4a4740", "health": "New", "lead": "Leo", "namespace": "quantlay-ops"},
            {"key": "AL", "name": "Axis Learning", "color": "#6e5b8a", "health": "New", "lead": "Leo", "namespace": "axis-learning"}
        ]'::jsonb) with ordinality as t(p, n)
        on conflict (key) do nothing;
    end if;
end
$seed$;

-- ---- helpers ----

create or replace function work._refuse(_code text, _detail text) returns void language plpgsql as $$
declare
    _state text := case _code
        when 'WORK_NOT_FOUND' then 'WK404'
        when 'WORK_NO_ACTOR' then 'WK403'
        when 'WORK_NOT_FILED' then 'WK409' when 'WORK_KEY_TAKEN' then 'WK409'
        when 'WORK_THREAD_FULL' then 'WK409' when 'WORK_BOARD_FULL' then 'WK409'
        else 'WK400' end;
begin
    raise exception using errcode = _state, message = _detail, hint = _code;
end $$;

-- Python's repr of a JSON value in a refusal: 'QL', None, 3
create or replace function work._repr(_v jsonb) returns text language sql immutable as $$
    select case when _v is null or _v = 'null'::jsonb then 'None'
                when jsonb_typeof(_v) = 'string' then '''' || (_v #>> '{}') || ''''
                else _v::text end
$$;

create or replace function work._absent(_v jsonb) returns boolean language sql immutable as $$
    select _v is null or _v = 'null'::jsonb
$$;

-- Python's str.strip()
create or replace function work._strip(_s text) returns text language sql immutable as $$
    select regexp_replace(_s, '^\s+|\s+$', '', 'g')
$$;

create or replace function work._limit(_name text) returns int language sql immutable as $$
    select case _name when 'name' then 80 when 'title' then 200 when 'text' then 8000 when 'url' then 2000
                      when 'short' then 120 end
$$;

create or replace function work._text(_b jsonb, _key text, _limit text, _required boolean default false)
returns text language plpgsql as $$
declare
    _v jsonb := _b -> _key;
    _s text;
begin
    if work._absent(_v) then
        if _required then perform work._refuse('WORK_BAD_INTENT', _key || ' is required'); end if;
        return null;
    end if;
    if jsonb_typeof(_v) <> 'string' then perform work._refuse('WORK_BAD_INTENT', _key || ' must be text'); end if;
    _s := work._strip(_v #>> '{}');
    if _required and _s = '' then perform work._refuse('WORK_BAD_INTENT', _key || ' must not be empty'); end if;
    if char_length(_s) > work._limit(_limit) then
        perform work._refuse('WORK_TOO_LONG', format('%s is longer than %s characters', _key, work._limit(_limit)));
    end if;
    return _s;
end $$;

create or replace function work._int(_b jsonb, _key text, _lo int default null, _hi int default null,
                                     _required boolean default true)
returns bigint language plpgsql as $$
declare
    _v jsonb := _b -> _key;
    _n numeric;
begin
    if work._absent(_v) and not _required then return null; end if;
    if work._absent(_v) or jsonb_typeof(_v) <> 'number' or _v::text !~ '^-?[0-9]{1,18}$' then
        perform work._refuse('WORK_BAD_INTENT', _key || ' must be a whole number');
    end if;
    _n := _v::text::numeric;
    if (_lo is not null and _n < _lo) or (_hi is not null and _n > _hi) then
        perform work._refuse('WORK_BAD_INTENT', format('%s must be %s–%s', _key, coalesce(_lo::text, 'None'), coalesce(_hi::text, 'None')));
    end if;
    return _n::bigint;
end $$;

-- the value, or the default when it is missing or null, refused unless one of the options
create or replace function work._choice(_b jsonb, _key text, _options text[], _default text default null)
returns text language plpgsql as $$
declare
    _v jsonb := _b -> _key;
begin
    if work._absent(_v) then
        if _default is null then return null; end if;
        _v := to_jsonb(_default);
    end if;
    if jsonb_typeof(_v) <> 'string' or not ((_v #>> '{}') = any (_options)) then
        perform work._refuse('WORK_BAD_INTENT', format('%s must be one of %s', _key, array_to_string(_options, ', ')));
    end if;
    return _v #>> '{}';
end $$;

-- (host, path) of a web address, as urlsplit reads them
create or replace function work._split(_url text, out host text, out path text) language sql immutable as $$
    select m[1], coalesce(m[2], '') from (select regexp_match(_url, '^[A-Za-z][A-Za-z0-9+.-]*://([^/?#]*)([^?#]*)') as m) t
$$;

create or replace function work._url(_v jsonb) returns text language plpgsql as $$
declare
    _u text;
begin
    if _v is null or jsonb_typeof(_v) <> 'string' then perform work._refuse('WORK_BAD_LINK', 'a link is an address'); end if;
    _u := work._strip(_v #>> '{}');
    if _u !~* '^https?://' or coalesce((work._split(_u)).host, '') = '' or char_length(_u) > 2000 then
        perform work._refuse('WORK_BAD_LINK', 'not a web address: ' || left(_u, 120));
    end if;
    return _u;
end $$;

-- a claude.ai artifact or a Figma file is a canvas, a GitHub pull request or Actions run is one, Docs,
-- Notion or Markdown is a doc, anything else a link
create or replace function work.link_kind(_url text) returns text language sql immutable as $$
    select case
        when (h = 'claude.ai' and position('/artifact/' in p) > 0) or h like '%figma.com' then 'canvas'
        when h = 'github.com' and p ~ '^/[^/]+/[^/]+/pull/[0-9]+' then 'pr'
        when h = 'github.com' and position('/actions/runs/' in p) > 0 then 'run'
        when h = 'docs.google.com' or h like '%notion.so' or h like '%notion.site' or p like '%.md' then 'doc'
        else 'link' end
    from (select lower(s.host) as h, s.path as p from work._split(_url) s) t
$$;

create or replace function work._link_title(_link jsonb) returns text language plpgsql immutable as $$
declare
    _host text;
    _segs text[];
begin
    if coalesce(_link ->> 'label', '') <> '' then return _link ->> 'label'; end if;
    select s.host, array(select x from unnest(string_to_array(s.path, '/')) x where x <> '')
      into _host, _segs from work._split(_link ->> 'url') s;
    if _link ->> 'kind' = 'pr' and cardinality(_segs) >= 4 then return _segs[2] || '#' || _segs[4]; end if;
    if _host = 'claude.ai' and cardinality(_segs) > 0 then return 'artifact ' || left(_segs[cardinality(_segs)], 8); end if;
    if cardinality(_segs) > 0 then return _host || ' · ' || _segs[cardinality(_segs)]; end if;
    return _host;
end $$;

create or replace function work._status_word(_s text) returns text language sql immutable as $$
    select case when _s = 'doing' then 'in progress' else _s end
$$;

create or replace function work._statuses() returns text[] language sql immutable as $$
    select array['inbox', 'backlog', 'todo', 'doing', 'review', 'done']
$$;

create or replace function work._kinds() returns text[] language sql immutable as $$
    select array['feat', 'fix', 'chore', 'alert']
$$;

create or replace function work._me() returns text language sql stable as $$
    select coalesce((select people ->> 0 from work.meta), 'Leo')
$$;

-- a person or agent named in an intent: unassigned, me (the board's first person), a person by name, else lower case
create or replace function work._who(_w jsonb) returns text language plpgsql as $$
declare
    _s text := case when work._absent(_w) then '' when jsonb_typeof(_w) = 'string' then _w #>> '{}' else _w::text end;
    _me text := work._me();
begin
    _s := work._strip(_s);
    if _s = '' or lower(_s) in ('unassigned', 'nobody') then return 'unassigned'; end if;
    if lower(_s) in ('me', lower(_me)) then return _me; end if;
    if char_length(_s) > 80 then perform work._refuse('WORK_TOO_LONG', 'a name is at most 80 characters'); end if;
    return coalesce((select p from work.meta, jsonb_array_elements_text(people) p where lower(p) = lower(_s) limit 1), lower(_s));
end $$;

create or replace function work._project(_key jsonb) returns jsonb language sql stable as $$
    select data from work.projects where jsonb_typeof(_key) = 'string' and key = _key #>> '{}'
$$;

create or replace function work._epic(_key jsonb) returns jsonb language sql stable as $$
    select data from work.epics where jsonb_typeof(_key) = 'string' and key = _key #>> '{}'
$$;

create or replace function work._issue(_b jsonb) returns jsonb language plpgsql as $$
declare
    _n bigint := work._int(_b, 'id', 1);
    _i jsonb;
begin
    select data into _i from work.issues where id = _n for update;
    if _i is null then perform work._refuse('WORK_NOT_FOUND', format('no issue #%s on the board', _n)); end if;
    return _i;
end $$;

create or replace function work._note(_i jsonb, _text text, _at text, _who text default 'board', _card jsonb default null)
returns jsonb language plpgsql as $$
declare
    _thread jsonb := coalesce(_i -> 'thread', '[]'::jsonb);
begin
    if jsonb_array_length(_thread) >= 2000 then
        perform work._refuse('WORK_THREAD_FULL', format('#%s has 2000 turns; start a new issue', _i ->> 'id'));
    end if;
    return _i || jsonb_build_object(
        'thread', _thread || jsonb_build_array(jsonb_build_object('who', _who, 'text', _text, 'at', _at)
                                               || case when _card is null then '{}'::jsonb else jsonb_build_object('card', _card) end),
        'updatedAt', _at);
end $$;

-- write an issue back if it changed, and say so for this change
create or replace function work._save(_old jsonb, _new jsonb) returns void language plpgsql as $$
begin
    if _new is distinct from _old then
        update work.issues set data = _new where id = (_new ->> 'id')::int;
        perform set_config('work.changed', '1', true);
    end if;
end $$;

create or replace function work.next_epic_key(_project text) returns text language plpgsql stable as $$
declare
    _n int := (select count(*) from work.epics where data ->> 'project' = _project) + 1;
begin
    while exists (select 1 from work.epics where key = _project || '-E' || _n) loop
        _n := _n + 1;
    end loop;
    return _project || '-E' || _n;
end $$;

-- ---- the intents: each takes the intent, the actor and the time, and returns the reply ----

create or replace function work._add_project(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _name text := work._text(_b, 'name', 'name', true);
    _taken text[] := array(select key from work.projects);
    _key text;
    _words text[];
begin
    if not work._absent(_b -> 'key') then
        -- a key chosen by the caller (an agent writing /<KEY>/project.md); the console lets the board derive one
        if jsonb_typeof(_b -> 'key') <> 'string' or (_b ->> 'key') !~ '^[A-Z]{2,3}$' then
            perform work._refuse('WORK_BAD_INTENT', 'a project''s key is two or three capitals');
        end if;
        _key := _b ->> 'key';
        if _key = any (_taken) then perform work._refuse('WORK_KEY_TAKEN', _key || ' is taken'); end if;
    else
        _words := array(select w from unnest(regexp_split_to_array(_name, '\s+')) w where w <> '');
        _key := upper(coalesce(left(_words[1], 1), '') || coalesce(left(_words[2], 1), ''));
        if char_length(_key) < 2 then
            _key := upper(_key || case when char_length(coalesce(_words[1], '')) > 1 then substr(_words[1], 2, 1) else 'P' end);
        end if;
        for _c in 0..25 loop
            exit when not (_key = any (_taken));
            _key := left(_key, 1) || chr(65 + _c);
        end loop;
        if _key = any (_taken) then perform work._refuse('WORK_KEY_TAKEN', 'no free key for ' || _name); end if;
    end if;
    insert into work.projects (key, position, data)
    values (_key, coalesce((select max(position) from work.projects), 0) + 1,
            jsonb_build_object('key', _key, 'name', _name, 'color', '#6e5b8a', 'health', 'New',
                               'createdAt', _at, 'createdBy', _actor));
    perform set_config('work.changed', '1', true);
    return 'Made the project. Give it an epic next.';
end $$;

create or replace function work._add_epic(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _p jsonb := work._project(_b -> 'project');
    _title text;
    _team text;
    _target text;
    _key text;
begin
    if _p is null then perform work._refuse('WORK_NOT_FOUND', 'no project ' || work._repr(_b -> 'project')); end if;
    _title := work._text(_b, 'title', 'title', true);
    _team := work._choice(_b, 'team', array(select t ->> 'key' from work.meta, jsonb_array_elements(teams) t), 'product');
    _target := coalesce(nullif(work._text(_b, 'target', 'short'), ''), '—');
    _key := work.next_epic_key(_p ->> 'key');
    -- a key named by the caller (an agent writing /<P>/<KEY>/epic.md) must be the one the epic takes
    if not work._absent(_b -> 'key') and (_b ->> 'key') is distinct from _key then
        perform work._refuse('WORK_KEY_TAKEN', format('the next epic in %s is %s, not %s', _p ->> 'key', _key, _b ->> 'key'));
    end if;
    insert into work.epics (key, position, data)
    values (_key, coalesce((select max(position) from work.epics), 0) + 1,
            jsonb_build_object('key', _key, 'project', _p ->> 'key', 'title', _title, 'team', _team, 'target', _target,
                               'baseDone', 0, 'createdAt', _at, 'createdBy', _actor));
    perform set_config('work.changed', '1', true);
    return 'Added it to ' || (_p ->> 'name') || '.';
end $$;

create or replace function work._add_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _title text;
    _e jsonb;
    _inbox jsonb;
    _status text;
    _links jsonb := _b -> 'links';
    _seen text[] := '{}';
    _u text;
    _l jsonb;
    _id int := (select next_id from work.meta);
    _issue jsonb;
begin
    if (select count(*) from work.issues) >= 5000 then
        perform work._refuse('WORK_BOARD_FULL', 'the board holds 5000 issues');
    end if;
    _title := work._text(_b, 'title', 'title', true);
    -- a number named by the caller (an agent writing /<P>/<E>/<N>.md) must be the one the issue takes
    if not work._absent(_b -> 'id') and work._int(_b, 'id', 1) is distinct from _id then
        perform work._refuse('WORK_KEY_TAKEN', format('the next issue is #%s, not #%s', _id, _b ->> 'id'));
    end if;
    if not work._absent(_b -> 'epic') then
        _e := work._epic(_b -> 'epic');
        if _e is null then perform work._refuse('WORK_NOT_FOUND', 'no epic ' || work._repr(_b -> 'epic')); end if;
    end if;
    if _e is null then
        _inbox := work._project(_b -> 'project');
        if _inbox is null then
            perform work._refuse('WORK_NOT_FOUND', 'an issue goes under an epic, or into a project''s inbox');
        end if;
    end if;
    _status := case when _inbox is not null then 'inbox' else work._choice(_b, 'status', work._statuses(), 'todo') end;
    if _status = 'inbox' and _e is not null then _status := 'todo'; end if;
    -- body.get("links") or []
    if work._absent(_links) or _links in ('false', '0', '""', '[]', '{}') then _links := '[]'; end if;
    if jsonb_typeof(_links) <> 'array' or jsonb_array_length(_links) > 50 then
        perform work._refuse('WORK_BAD_LINK', 'links is a list of at most 50 addresses');
    end if;
    for _l in select x from jsonb_array_elements(_links) x loop
        _u := work._url(_l);
        if not (_u = any (_seen)) then _seen := _seen || _u; end if;
    end loop;
    _issue := jsonb_build_object(
        'id', _id, 'epic', _e ->> 'key', 'project', coalesce(_e ->> 'project', _inbox ->> 'key'), 'title', _title,
        'kind', work._choice(_b, 'kind', work._kinds(), 'feat'),
        'priority', case when work._absent(_b -> 'priority') then 2 else work._int(_b, 'priority', 0, 3, false) end,
        'status', _status, 'assignee', work._who(_b -> 'assignee'),
        'description', coalesce(work._text(_b, 'description', 'text'), ''),
        'links', coalesce((select jsonb_agg(jsonb_build_object('url', u, 'kind', work.link_kind(u)) order by n)
                           from unnest(_seen) with ordinality as t(u, n)), '[]'::jsonb),
        'thread', '[]'::jsonb, 'createdAt', _at, 'createdBy', _actor);
    _issue := work._note(_issue, case when _e is not null then 'Filed under ' || (_e ->> 'key') || '.'
                                      else 'Filed in the ' || (_inbox ->> 'name') || ' inbox.' end, _at);
    insert into work.issues (id, data) values (_id, _issue);
    update work.meta set next_id = next_id + 1;
    perform set_config('work.changed', '1', true);
    return format('Filed #%s. %s', _id, case _status
        when 'inbox' then 'It waits in the inbox until it is filed.'
        when 'backlog' then 'It sits in the backlog.'
        when 'doing' then 'It is in progress.'
        else 'It sits in ' || upper(left(_status, 1)) || lower(substr(_status, 2)) || '.' end);
end $$;

create or replace function work._move_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _to text := work._choice(_b, 'to', work._statuses());
    _new jsonb;
begin
    if _to is null then
        perform work._refuse('WORK_BAD_INTENT', 'to must be one of ' || array_to_string(work._statuses(), ', '));
    end if;
    if _i ->> 'status' = 'inbox' then
        perform work._refuse('WORK_NOT_FILED', format('#%s is still in the inbox; file it under an epic first', _i ->> 'id'));
    end if;
    if _to = 'inbox' then perform work._refuse('WORK_BAD_INTENT', 'an issue moves to backlog, todo, doing, review or done'); end if;
    if _to is not distinct from _i ->> 'status' then
        return format('#%s is already %s.', _i ->> 'id', work._status_word(_to));
    end if;
    _new := _i || jsonb_build_object('status', _to);
    if _to is distinct from 'doing' then _new := _new - 'run' - 'ask'; end if;
    perform work._save(_i, work._note(_new, 'Moved to ' || work._status_word(_to) || '.', _at));
    return format('Moved #%s to %s.', _i ->> 'id', work._status_word(_to));
end $$;

create or replace function work._assign_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _name text := work._who(_b -> 'who');
    _new jsonb;
begin
    if _name is not distinct from _i ->> 'assignee' then return format('#%s is already with %s.', _i ->> 'id', _name); end if;
    _new := _i || jsonb_build_object('assignee', _name);
    if not work._absent(_i -> 'run') and _i -> 'run' not in ('false', '0', '""', '[]', '{}')
       and not exists (select 1 from work.meta, jsonb_array_elements_text(agents) a where a = _name) then
        _new := _new - 'run';
    end if;
    perform work._save(_i, work._note(_new, case when _name = 'unassigned' then 'Unassigned.' else 'Assigned to ' || _name || '.' end, _at));
    return case when _name = 'unassigned' then format('#%s is unassigned.', _i ->> 'id')
                else format('#%s is with %s.', _i ->> 'id', _name) end;
end $$;

create or replace function work._answer_ask(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _ask jsonb := _i -> 'ask';
    _option bigint := work._int(_b, 'option', 0);
    _q text;
    _choice text;
begin
    if work._absent(_ask) or _ask in ('{}', '[]', '""', 'false', '0')
       or _option >= jsonb_array_length(coalesce(_ask -> 'options', '[]')) then
        perform work._refuse('WORK_NOT_FOUND', format('#%s has no question with that answer', _i ->> 'id'));
    end if;
    _q := coalesce(nullif(_ask ->> 'q', ''), _ask ->> 'question');
    _choice := _ask -> 'options' ->> _option::int;
    perform work._save(_i, work._note(
        (_i - 'ask') || jsonb_build_object('answer', jsonb_build_object('question', _q, 'choice', _choice, 'by', _actor, 'at', _at)),
        format('You answered “%s”: %s.', coalesce(_q, 'None'), _choice), _at));
    return format('%s has the answer: “%s”.', _i ->> 'assignee', _choice);
end $$;

create or replace function work._file_under(_i jsonb, _e jsonb) returns jsonb language sql immutable as $$
    select (_i || jsonb_build_object('epic', _e ->> 'key', 'project', _e ->> 'project', 'status', 'todo')
               || case when _i ->> 'kind' = 'alert' then '{"kind": "fix"}'::jsonb else '{}'::jsonb end) - 'suggest'
$$;

create or replace function work._file_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _e jsonb;
begin
    if _i ->> 'status' is distinct from 'inbox' then
        perform work._refuse('WORK_BAD_INTENT', format('#%s is not in the inbox', _i ->> 'id'));
    end if;
    _e := work._epic(case when work._absent(_b -> 'epic') or _b -> 'epic' in ('""', 'false', '0') then _i -> 'suggest'
                          else _b -> 'epic' end);
    if _e is null then perform work._refuse('WORK_NOT_FOUND', format('file #%s where? name an epic', _i ->> 'id')); end if;
    perform work._save(_i, work._note(work._file_under(_i, _e), 'Filed under ' || (_e ->> 'key') || '.', _at));
    return format('Filed #%s under %s.', _i ->> 'id', _e ->> 'key');
end $$;

create or replace function work._edit_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _new jsonb := _i;
    _changed text[] := '{}';
    _title text;
    _description text;
    _kind text;
    _priority bigint;
    _e jsonb;
    _reviewer text;
    _branch text;
    _words text;
begin
    _title := work._text(_b, 'title', 'title');
    if not work._absent(_b -> 'title') and coalesce(_title, '') = '' then
        perform work._refuse('WORK_BAD_INTENT', 'an issue needs a title');
    end if;
    if coalesce(_title, '') <> '' and _title is distinct from _new ->> 'title' then
        _new := _new || jsonb_build_object('title', _title);
        _changed := _changed || 'title'::text;
    end if;
    _description := work._text(_b, 'description', 'text');
    if _description is not null and _description is distinct from coalesce(_new ->> 'description', '') then
        _new := _new || jsonb_build_object('description', _description);
        _changed := _changed || 'description'::text;
    end if;
    _kind := work._choice(_b, 'kind', work._kinds());
    if coalesce(_kind, '') <> '' and _kind is distinct from _new ->> 'kind' then
        _new := _new || jsonb_build_object('kind', _kind);
        _changed := _changed || ('kind → ' || upper(_kind));
    end if;
    _priority := work._int(_b, 'priority', 0, 3, false);
    if _priority is not null and _priority is distinct from (_new ->> 'priority')::int then
        _new := _new || jsonb_build_object('priority', _priority);
        _changed := _changed || ('priority → P' || _priority);
    end if;
    if not work._absent(_b -> 'epic') then
        _e := work._epic(_b -> 'epic');
        if _e is null then perform work._refuse('WORK_NOT_FOUND', 'no epic ' || work._repr(_b -> 'epic')); end if;
        if (_e ->> 'key') is distinct from _new ->> 'epic' then
            if _new ->> 'status' = 'inbox' then
                _new := work._file_under(_new, _e);
            else
                _new := _new || jsonb_build_object('epic', _e ->> 'key', 'project', _e ->> 'project');
            end if;
            _changed := _changed || ('epic → ' || (_e ->> 'key'));
        end if;
    end if;
    _reviewer := work._text(_b, 'reviewer', 'name');
    if _reviewer is not null and _reviewer is distinct from coalesce(_new ->> 'reviewer', '') then
        if _reviewer <> '' then
            _new := _new || jsonb_build_object('reviewer', work._who(to_jsonb(_reviewer)));
            _changed := _changed || ('reviewer → ' || (_new ->> 'reviewer'));
        else
            _new := _new - 'reviewer';
            _changed := _changed || 'no reviewer'::text;
        end if;
    end if;
    _branch := work._text(_b, 'branch', 'short');
    if _branch is not null and _branch is distinct from coalesce(_new ->> 'branch', '') then
        if _branch <> '' then
            _new := _new || jsonb_build_object('branch', _branch);
        else
            _new := _new - 'branch';
        end if;
        _changed := _changed || ('branch → ' || coalesce(nullif(_branch, ''), 'none'));
    end if;
    if cardinality(_changed) = 0 then return format('Nothing changed on #%s.', _i ->> 'id'); end if;
    _words := array_to_string(_changed, ', ');
    perform work._save(_i, work._note(_new, upper(left(_words, 1)) || substr(_words, 2) || '.', _at));
    return format('Changed #%s: %s.', _i ->> 'id', _words);
end $$;

create or replace function work._comment_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _text text := work._text(_b, 'text', 'text', true);
begin
    perform work._save(_i, work._note(_i, _text, _at, _actor));
    return format('Commented on #%s.', _i ->> 'id');
end $$;

create or replace function work._link_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _url text := work._url(_b -> 'url');
    _links jsonb := coalesce(_i -> 'links', '[]'::jsonb);
    _label text;
    _link jsonb;
    _kind text;
begin
    if exists (select 1 from jsonb_array_elements(_links) l where l ->> 'url' = _url) then
        return format('#%s already links it.', _i ->> 'id');
    end if;
    if jsonb_array_length(_links) >= 50 then
        perform work._refuse('WORK_BAD_LINK', format('#%s already has 50 links', _i ->> 'id'));
    end if;
    _label := nullif(work._text(_b, 'label', 'short'), '');
    _link := jsonb_build_object('url', _url, 'kind', work.link_kind(_url))
             || case when _label is null then '{}'::jsonb else jsonb_build_object('label', _label) end;
    _kind := case _link ->> 'kind' when 'canvas' then 'canvas' when 'pr' then 'pull request' when 'run' then 'CI run'
                                   when 'doc' then 'doc' else 'link' end;
    perform work._save(_i, work._note(_i || jsonb_build_object('links', _links || jsonb_build_array(_link)),
                                      format('Linked %s %s.', _kind, work._link_title(_link)), _at));
    return format('Linked %s %s to #%s.', _kind, work._link_title(_link), _i ->> 'id');
end $$;

create or replace function work._unlink_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _url text := work._url(_b -> 'url');
    _link jsonb := (select l from jsonb_array_elements(coalesce(_i -> 'links', '[]'::jsonb)) l where l ->> 'url' = _url limit 1);
begin
    if _link is null then
        perform work._refuse('WORK_NOT_FOUND', format('#%s does not link %s', _i ->> 'id', left(_url, 120)));
    end if;
    perform work._save(_i, work._note(
        _i || jsonb_build_object('links', coalesce((select jsonb_agg(l order by n) from jsonb_array_elements(_i -> 'links')
                                                    with ordinality as t(l, n) where l ->> 'url' <> _url), '[]'::jsonb)),
        'Removed the link ' || work._link_title(_link) || '.', _at));
    return format('Removed %s from #%s.', work._link_title(_link), _i ->> 'id');
end $$;

create or replace function work._pause_run(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _run jsonb := _i -> 'run';
    _pause jsonb := coalesce(_b -> 'pause', 'true');
    _paused boolean;
begin
    if jsonb_typeof(_pause) <> 'boolean' then perform work._refuse('WORK_BAD_INTENT', 'pause is true or false'); end if;
    if work._absent(_run) or _run in ('{}', '[]', '""', 'false', '0') then
        perform work._refuse('WORK_NOT_FOUND', format('nothing is running on #%s', _i ->> 'id'));
    end if;
    _paused := coalesce(_run -> 'paused', 'false') not in ('false', 'null', '0', '""', '[]', '{}');
    if _paused = (_pause = 'true') then
        return format('#%s is already %s.', _i ->> 'id', case when _pause = 'true' then 'paused' else 'running' end);
    end if;
    perform work._save(_i, work._note(_i || jsonb_build_object('run', _run || jsonb_build_object('paused', _pause)),
        case when _pause = 'true' then 'Paused the run. Nothing half-written will land.' else 'Resumed the run.' end, _at));
    return format(case when _pause = 'true' then 'Paused #%s.' else 'Resumed #%s.' end, _i ->> 'id');
end $$;

create or replace function work._take_over(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _me text := work._me();
    _was text;
    _new jsonb;
begin
    if _i ->> 'assignee' is not distinct from _me then return format('#%s is already yours.', _i ->> 'id'); end if;
    _was := coalesce(_i ->> 'assignee', 'unassigned');
    _new := (_i || jsonb_build_object('assignee', _me)) - 'run' - 'ask';
    if _new ->> 'status' in ('backlog', 'todo') then _new := _new || '{"status": "doing"}'; end if;
    perform work._save(_i, work._note(_new,
        format('%s took it over%s%s.', _me, case when _was = 'unassigned' then '' else ' from ' || _was end,
               case when coalesce(_i ->> 'branch', '') <> '' then '; ' || (_i ->> 'branch') || ' has everything so far' else '' end),
        _at, 'board',
        jsonb_build_object('label', 'HANDED OVER', 'title', format('#%s · %s', _i ->> 'id', _i ->> 'title'),
                           'meta', _was || ' → ' || _me)));
    return format('#%s is yours now.', _i ->> 'id');
end $$;

-- The harness's own changes, never the console's (work.intents refuses them): the run an agent works an issue in and
-- the question it waits on, with a note in the thread as whoever it names (agent_harness.backend.board_dispatch), and
-- the board's agents, who are the agents online on the agent server.
create or replace function work._run_issue(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _i jsonb := work._issue(_b);
    _new jsonb := _i;
begin
    if _b ? 'run' then
        _new := case when jsonb_typeof(_b -> 'run') = 'object' then _new || jsonb_build_object('run', _b -> 'run')
                     else _new - 'run' end;
    end if;
    if _b ? 'ask' then
        _new := case when jsonb_typeof(_b -> 'ask') = 'object' then (_new - 'answer') || jsonb_build_object('ask', _b -> 'ask')
                     else _new - 'ask' end;
    end if;
    if coalesce(work._strip(_b ->> 'note'), '') <> '' then
        _new := work._note(_new, _b ->> 'note', _at, coalesce(nullif(work._strip(_b ->> 'who'), ''), 'board'));
    end if;
    perform work._save(_i, _new);
    return format('#%s is up to date.', _i ->> 'id');
end $$;

create or replace function work._set_agents(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _agents jsonb := _b -> 'agents';
begin
    if jsonb_typeof(_agents) is distinct from 'array'
       or exists (select 1 from jsonb_array_elements(_agents) a where jsonb_typeof(a) <> 'string') then
        perform work._refuse('WORK_BAD_INTENT', 'agents is a list of names');
    end if;
    if _agents is distinct from (select agents from work.meta) then
        update work.meta set agents = _agents;
        perform set_config('work.changed', '1', true);
    end if;
    return 'The board''s agents are up to date.';
end $$;

create or replace function work.intent_names() returns text[] language sql immutable as $$
    select array['add_epic', 'add_issue', 'add_project', 'answer_ask', 'assign_issue', 'comment_issue', 'edit_issue',
                 'file_issue', 'link_issue', 'move_issue', 'pause_run', 'run_issue', 'set_agents', 'take_over',
                 'unlink_issue']
$$;

create or replace function work._apply_one(_b jsonb, _actor text, _at text) returns text language plpgsql as $$
declare
    _name text := case when jsonb_typeof(_b) = 'object' and jsonb_typeof(_b -> 'intent') = 'string' then _b ->> 'intent' end;
begin
    if _name is null or not (_name = any (work.intent_names())) then
        perform work._refuse('WORK_UNKNOWN_INTENT', 'intent must be one of ' || array_to_string(work.intent_names(), ', '));
    end if;
    return case _name
        when 'add_project' then work._add_project(_b, _actor, _at)
        when 'add_epic' then work._add_epic(_b, _actor, _at)
        when 'add_issue' then work._add_issue(_b, _actor, _at)
        when 'move_issue' then work._move_issue(_b, _actor, _at)
        when 'assign_issue' then work._assign_issue(_b, _actor, _at)
        when 'answer_ask' then work._answer_ask(_b, _actor, _at)
        when 'file_issue' then work._file_issue(_b, _actor, _at)
        when 'edit_issue' then work._edit_issue(_b, _actor, _at)
        when 'comment_issue' then work._comment_issue(_b, _actor, _at)
        when 'link_issue' then work._link_issue(_b, _actor, _at)
        when 'unlink_issue' then work._unlink_issue(_b, _actor, _at)
        when 'pause_run' then work._pause_run(_b, _actor, _at)
        when 'run_issue' then work._run_issue(_b, _actor, _at)
        when 'set_agents' then work._set_agents(_b, _actor, _at)
        when 'take_over' then work._take_over(_b, _actor, _at) end;
end $$;

-- ---- the API ----

-- A change, announced on the channel `work_board` once it commits (Postgres NOTIFY), so the agent server publishes it as
-- the event `board.changed` (agent-protocol APS_DATABASE_EVENTS) and the dispatcher acts on it as it happens
-- (backend/board_dispatch.py). The dispatcher's own changes (as `board`) aren't announced: they never need it again.
create or replace function work._announce(_version bigint, _actor text, _intents jsonb) returns void language sql as $$
    select pg_notify('work_board', jsonb_build_object(
        'kind', 'changed', 'id', 'work-' || _version, 'version', _version, 'actor', _actor,
        'intents', coalesce((select jsonb_agg(distinct x ->> 'intent') from jsonb_array_elements(_intents) x), '[]'))::text)
    where _actor is distinct from 'board';
$$;

-- Apply intents in order, all or none, as `_actor`: {"replies": [...], "changed": bool, "version": n}.
create or replace function work.apply_all(_intents jsonb, _actor text) returns jsonb language plpgsql as $$
declare
    _at text := to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"');
    _replies jsonb := '[]';
    _intent jsonb;
    _version bigint;
    _changed boolean;
begin
    if coalesce(work._strip(_actor), '') = '' then perform work._refuse('WORK_NO_ACTOR', 'a change names who makes it'); end if;
    if jsonb_typeof(_intents) <> 'array' then perform work._refuse('WORK_BAD_INTENT', 'intents is a list'); end if;
    perform 1 from work.meta where id = 1 for update;   -- one change at a time, whoever makes it
    perform set_config('work.changed', '', true);
    for _intent in select x from jsonb_array_elements(_intents) x loop
        _replies := _replies || to_jsonb(work._apply_one(_intent, _actor, _at));
    end loop;
    _changed := current_setting('work.changed', true) = '1';
    perform set_config('work.changed', '', true);
    if _changed then
        update work.meta set version = version + 1, updated_at = clock_timestamp() returning version into _version;
        insert into work.log (version, actor, intents, replies) values (_version, _actor, _intents, _replies);
        perform work._announce(_version, _actor, _intents);
    else
        select version into _version from work.meta;
    end if;
    return jsonb_build_object('replies', _replies, 'changed', _changed, 'version', _version);
end $$;

-- How long ago, as the board prints it: now, 12m, 3h, 2d.
create or replace function work.age(_at text) returns text language plpgsql stable as $$
declare
    _seconds numeric;
begin
    if _at is null then return ''; end if;
    _seconds := extract(epoch from now() - _at::timestamptz);
    return case when _seconds < 60 then 'now' when _seconds < 3600 then floor(_seconds / 60) || 'm'
                when _seconds < 86400 then floor(_seconds / 3600) || 'h' else floor(_seconds / 86400) || 'd' end;
exception when others then
    return '';
end $$;

-- The board as the console reads it: each issue's age counted now, and the version.
create or replace function work.board() returns jsonb language sql stable
security definer set search_path = pg_catalog, pg_temp as $$
    select jsonb_build_object(
        'object', 'QuantlayWorkV1', 'teams', m.teams, 'people', m.people, 'agents', m.agents, 'nextId', m.next_id,
        'version', m.version,
        'projects', coalesce((select jsonb_agg(data order by position, key) from work.projects), '[]'::jsonb),
        'epics', coalesce((select jsonb_agg(data order by position, key) from work.epics), '[]'::jsonb),
        'issues', coalesce((select jsonb_agg(data || jsonb_build_object('age', work.age(data ->> 'createdAt')) order by id)
                            from work.issues), '[]'::jsonb))
    from work.meta m
$$;

comment on function work.board() is 'HTTP GET /api/work
@allow_anonymous';

-- The console's change: one intent, by the person the console's proxy names in X-Work-Actor (it signs them
-- in through Cloudflare Access first). {"board", "reply", "changed"}.
create or replace function work.intents(_intent jsonb, _headers json default null) returns jsonb language plpgsql
security definer set search_path = pg_catalog, pg_temp as $$
declare
    _actor text := (select value from json_each_text(coalesce(_headers, '{}'::json)) where lower(key) = 'x-work-actor' limit 1);
    _done jsonb;
begin
    if coalesce(work._strip(_actor), '') = '' then
        perform work._refuse('WORK_NO_ACTOR', 'X-Work-Actor is missing: changes come through the console''s sign-in');
    end if;
    if jsonb_typeof(_intent) = 'object' and _intent ->> 'intent' in ('run_issue', 'set_agents') then
        perform work._refuse('WORK_UNKNOWN_INTENT', 'an agent''s run and the board''s agents are the harness''s to set');
    end if;
    _done := work.apply_all(jsonb_build_array(_intent), _actor);
    return jsonb_build_object('board', work.board(), 'reply', _done -> 'replies' -> 0, 'changed', _done -> 'changed');
end $$;

comment on function work.intents(jsonb, json) is 'HTTP POST /api/work/intents
@allow_anonymous
@body_parameter_name _intent
@request_headers_mode parameter
@request_headers_parameter_name _headers';

-- Wait until the board is past `_since` (at most `_wait` seconds, up to 55), then answer with the board and
-- what changed since: {"version", "changed": true, "board", "changes": [{version, at, actor, intents, replies}]}.
-- Unchanged after the wait: {"version", "changed": false}. The console asks again with the version it has.
create or replace function work.changes(_since bigint, _wait int default 25) returns jsonb language plpgsql volatile
security definer set search_path = pg_catalog, pg_temp as $$
declare
    _until timestamptz := clock_timestamp() + make_interval(secs => least(greatest(coalesce(_wait, 0), 0), 55));
    _version bigint;
begin
    loop
        select version into _version from work.meta;
        exit when _version > coalesce(_since, 0) or clock_timestamp() >= _until;
        perform pg_sleep(0.5);
    end loop;
    if _version <= coalesce(_since, 0) then return jsonb_build_object('version', _version, 'changed', false); end if;
    return jsonb_build_object('version', _version, 'changed', true, 'board', work.board(),
        'changes', coalesce((select jsonb_agg(jsonb_build_object('version', version, 'at', at, 'actor', actor,
                                                                 'intents', intents, 'replies', replies) order by version)
                             from (select * from work.log where version > coalesce(_since, 0) order by version desc limit 50) l),
                            '[]'::jsonb));
end $$;

comment on function work.changes(bigint, int) is 'HTTP GET /api/work/changes
@allow_anonymous
@timeout 60 seconds';

-- Replace whatever is stored with a QuantlayWorkV1 board (the ops service's SQLite work_board row, moving here).
create or replace function work.load(_board jsonb, _actor text) returns bigint language plpgsql as $$
declare
    _version bigint;
begin
    if jsonb_typeof(_board) <> 'object' or _board ->> 'object' is distinct from 'QuantlayWorkV1' then
        perform work._refuse('WORK_BAD_INTENT', 'not a QuantlayWorkV1 board');
    end if;
    perform 1 from work.meta where id = 1 for update;
    delete from work.issues;
    delete from work.epics;
    delete from work.projects;
    insert into work.projects (key, position, data)
    select p ->> 'key', n, p from jsonb_array_elements(coalesce(_board -> 'projects', '[]')) with ordinality as t(p, n);
    insert into work.epics (key, position, data)
    select e ->> 'key', n, e from jsonb_array_elements(coalesce(_board -> 'epics', '[]')) with ordinality as t(e, n);
    insert into work.issues (id, data)
    select (i ->> 'id')::int, i - 'age' from jsonb_array_elements(coalesce(_board -> 'issues', '[]')) i;
    update work.meta set
        teams = coalesce(_board -> 'teams', teams), people = coalesce(_board -> 'people', people),
        agents = coalesce(_board -> 'agents', agents),
        next_id = coalesce((_board ->> 'nextId')::int, (select coalesce(max(id), 0) + 1 from work.issues)),
        version = version + 1, updated_at = clock_timestamp()
    returning version into _version;
    insert into work.log (version, actor, intents, replies) values (_version, _actor, '[{"intent": "load"}]', '[]');
    perform work._announce(_version, _actor, '[{"intent": "load"}]');
    return _version;
end $$;

-- Only the owner, and the logins granted the three endpoints, run anything here.
revoke all on schema work from public;
revoke all on all functions in schema work from public;

-- Boards seeded before the harness's agents worked them name builder, reviewer, releaser, triage and steward as
-- their agents, and nothing answers to those names now. estate-ops takes their place, and their open issues, each
-- with a note in its thread. Once: a board without those names is left as it is.
do $agents$
declare
    _gone constant text[] := array['builder', 'reviewer', 'releaser', 'triage', 'steward'];
    _moves jsonb;
begin
    if not exists (select 1 from work.meta where agents ?| _gone) then return; end if;
    update work.meta set agents = '["estate-ops"]'::jsonb || coalesce(
        (select jsonb_agg(a order by n) from jsonb_array_elements_text(agents) with ordinality as t(a, n)
          where a <> 'estate-ops' and not (a = any (_gone))), '[]'::jsonb);
    select jsonb_agg(jsonb_build_object('intent', 'assign_issue', 'id', id, 'who', 'estate-ops') order by id)
      into _moves
      from work.issues where data ->> 'assignee' = any (_gone) and data ->> 'status' is distinct from 'done';
    if _moves is not null then
        perform work.apply_all(_moves, 'board');
    end if;
end
$agents$;
