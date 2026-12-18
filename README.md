# StintLab

Estrategia de endurance para iRacing, pensada para el Daytona 24 de Red Cuyy (GTP, 4 pilotos)
y diseñada para que después la use cualquier equipo.

- **Planner:** plan de stints con gasolina, llantas, paradas, disponibilidad, máximo continuo y mínimo de manejo.
- **Rivales:** infiere la estrategia de los demás autos (largo de stint, tipo de parada, próxima ventana, ritmo por piloto).
- **Veredicto de pelea:** ¿atacar, no pelear (el ciclo de paradas te lo da), conservar, defender?
- **En vivo:** agente en la PC con iRacing → Supabase → tablero para el estratega y ventana compacta para el piloto.

## Instalación

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev,app]"                            # Mac / tablero
pip install -e ".[dev,agent]"                          # PC Windows con iRacing
python -m pytest -q
```

## Uso

```bash
# Plan previo (números de ejemplo ficticios)
python -m stintlab.io examples/daytona_gtp_example.json

# Probar el tablero sin iRacing
python -m stintlab.live.simulate --hours 3
STINTLAB_NO_REFRESH=1 streamlit run app/dashboard.py     # fuente: "Grabación local"

# Carrera real (PC Windows, iRacing abierto, conectado como piloto o crew)
python -m stintlab.live.agent --car-number 48

# Tablero
streamlit run app/dashboard.py                # estratega
#   http://localhost:8501/?compact=1&session=<SubSessionID>   → ventana chica para el piloto
```

## Supabase (una sola vez)

1. Crear un proyecto en supabase.com.
2. SQL Editor → pegar y ejecutar `supabase/schema.sql`.
3. En la PC del agente: copiar `.env.example` a `.env` con la **service key** (solo ahí).
4. En el tablero: copiar `.streamlit/secrets.toml.example` a `.streamlit/secrets.toml` con la **anon key**.

Para que los demás vean el tablero sin instalar nada, se puede publicar en Streamlit Community Cloud
con los mismos secrets (solo la anon key).

## Estructura

```
src/stintlab/core/     motor puro (planner, rivales) – sin dependencias
src/stintlab/live/     tracker (puro), agente pyirsdk, sinks, simulador
src/stintlab/board.py  lógica del tablero (testeable)
app/dashboard.py       Streamlit
supabase/schema.sql    tablas + RLS
```
