-- StintLab: esquema para Supabase. Pegar en SQL Editor y ejecutar una vez.
-- Lectura pública con la anon key (el tablero). Escritura solo con la service key (el agente).

create table if not exists laps (
  session_id     text    not null,
  car_idx        int     not null,
  lap            int     not null,
  t_cross        double precision not null,
  lap_time       double precision,
  driver         text,
  team           text,
  car_class      text,
  position       int,
  class_position int,
  pit_lap        boolean default false,
  inserted_at    timestamptz default now(),
  primary key (session_id, car_idx, lap)
);

create table if not exists stops (
  session_id    text   not null,
  car_idx       int    not null,
  lap           int    not null,
  t_in          double precision not null,
  t_out         double precision,
  driver_before text,
  driver_after  text,
  inserted_at   timestamptz default now(),
  primary key (session_id, car_idx, t_in)
);

create table if not exists team_state (
  session_id    text primary key,
  session_time  double precision,
  time_remain   double precision,
  car_idx       int,
  lap           int,
  on_pit        boolean,
  driver        text,
  fuel_l        double precision,
  fuel_per_lap  double precision,
  laps_of_fuel  double precision,
  updated_at    timestamptz default now()
);

-- updated_at se refresca en cada upsert (con hora del servidor): el tablero lo usa para saber
-- si el agente sigue vivo. Sin esto, "default now()" solo aplica al insertar la primera vez.
create or replace function touch_updated_at() returns trigger language plpgsql as $$
begin
  new.updated_at := now();
  return new;
end $$;

drop trigger if exists team_state_touch on team_state;
create trigger team_state_touch before insert or update on team_state
  for each row execute function touch_updated_at();

create index if not exists laps_session_car on laps (session_id, car_idx);

alter table laps       enable row level security;
alter table stops      enable row level security;
alter table team_state enable row level security;

create policy "lectura publica laps"  on laps       for select using (true);
create policy "lectura publica stops" on stops      for select using (true);
create policy "lectura publica team"  on team_state for select using (true);

-- Realtime (opcional: el tablero hace polling, pero sirve para clientes futuros)
alter publication supabase_realtime add table team_state;
