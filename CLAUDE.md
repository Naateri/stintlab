# StintLab — brief para agentes de código

## Contexto
Herramienta de estrategia para el Daytona 24 de iRacing (finales de enero 2027), equipo Red Cuyy,
clase GTP, 4 pilotos con husos horarios parecidos. Renato deja su PC con iRacing prendida las 24 h
(otra persona puede ser respaldo). Objetivo: llegar a la V2 (tracker en vivo + decisiones de pelea).
Después: abrirla a cualquier equipo.

## Reglas de trabajo
- Python puro. `core/` y `live/tracker.py` sin dependencias externas: deben poder testearse en Mac.
- Renato desarrolla en Mac; iRacing y pyirsdk solo corren en Windows.
- Decisiones de producto no obvias: preguntarle a Renato, no asumir.
- No inventar reglas del evento: pedirlas del reglamento oficial.
- La service key de Supabase nunca va al repo ni al tablero.

## Decisiones tomadas
- Backend: **Supabase** (tablas laps, stops, team_state; lectura pública vía anon key + RLS).
- Tablero para quien NO maneja (estratega); el piloto puede usar `?compact=1` en una ventana chica.
- Siempre se graba local (`recordings/<SubSessionID>/*.jsonl`) además de Supabase.

## Estado (v0.2.0)
- Planner con disponibilidad, máximo continuo, mínimo de manejo (búsqueda de umbrales de urgencia),
  ritmo nocturno, carga de gasolina justa en el último stint, re-plan desde estado en vivo.
- Rivales: perfil por auto (stint típico, vueltas a la próxima parada, parada típica, cambio de piloto,
  ritmo por piloto), gap en pista y `battle_verdict` con bloqueo en pista antes de la primera parada.
- Agente pyirsdk + Tracker + sinks (JSONL y Supabase en hilo aparte, cola de reintento, team_state a 1 Hz).
- Tablero avisa si el agente dejó de mandar datos (`updated_at` vía trigger en Supabase).
- Simulador para probar el tablero sin iRacing. 19 tests pasando.

## Por verificar con iRacing real (prioridad alta)
1. ¿`FuelLevel` está disponible cuando estás conectado como crew/spectator del auto del equipo, o
   solo para quien maneja? Si no, el agente debe correr en la PC del piloto de turno.
2. `CarIdxLastLapTime` puede actualizarse unos frames después del cruce: confirmar que el tracker no
   graba el tiempo de la vuelta anterior. Si pasa, leer el tiempo 1 s después del cruce.
3. `DriverInfo.DriverCarIdx` como crew: confirmar que apunta al auto del equipo (si no, usar `--car-number`).
4. Si iRacing mide el stint por energía virtual además de gasolina, agregar ese recurso al CarSpec.
5. Reglas oficiales del evento: tiempo mín/máx por piloto, fair share, máximo continuo.

## Backlog
### Antes de Navidad
- Cargar datos reales de práctica (consumo y ritmo por piloto, día y noche) al escenario.
- Medir pit loss real en Daytona: lane loss, tasa de repostaje, llantas, cambio de piloto.
- Grabar con el agente (`--no-supabase`) prácticas y carreras de equipo: es el laboratorio.

### Hasta el 10 de enero
- Calibrar `battle_verdict` con sesiones grabadas (fight_cost_s_per_lap, margen).
- Detectar amarillas/caution (`SessionFlags`) y sugerir "parar ya" según vueltas de gasolina.
- Tabla de posiciones ajustada por paradas pendientes para toda la clase.
- Dos agentes simultáneos: hoy `stops` se deduplica por `t_in`, que difiere entre PCs. Deduplicar por
  (car_idx, lap) o redondear t_in.

### Hasta el 17 de enero
- Gantt de pilotos en el tablero y export CSV del plan.
- Publicar el tablero (Streamlit Community Cloud) y prueba real en una carrera larga de equipo.

### Última semana
- Congelar código. Ensayo general. Nada de features nuevas.

## Fuera de alcance por ahora
Usuarios/cuentas/pagos de la versión pública. Modelos de ML.
