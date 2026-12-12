# Huawei ESM-48150B1 para Home Assistant

Integración de Home Assistant para bancos de baterías **Huawei ESM-48150B1**
(y ESM-48100) leídos por **RS485 / Modbus RTU**, en local o a través de un
conversor RS485-TCP. **Solo lectura**: no escribe nada en las baterías.

Es una versión ampliada de la integración
[GImDX/huawei-esm48100-home-assistant](https://github.com/GImDX/huawei-esm48100-home-assistant)
(licencia MIT), con lo necesario para que funcione bien con las ESM-48150B1.
Usa el mismo dominio (`huawei_esm48100`), así que sustituye a la original
conservando entidades e historial.

## Qué añade sobre la original

- **Compatible con ESM-48150B1.** Estos módulos rechazan la etiqueta
  electrónica (función 0x41, excepción 0xE7); ahora se ignora y no impide
  arrancar.
- **Más robusta en el bus.** Reintenta una lectura fallida, arranca con los
  módulos que contestan (reintenta los que no) y los añade sola cuando vuelven.
- **Por módulo:** modo del módulo (carga / descarga / espera…), energía
  descargada en toda su vida y **estado de carga corregido**.
- **Dispositivo "Huawei ESM bank"** con: estado de carga corregido, energía
  almacenada, potencia, desequilibrio de celdas (mV), energía descargada en
  toda la vida (con ciclos equivalentes), módulos con datos, **Llena** y
  **Módulo sin datos**.
- **Por módulo (diagnóstico, se lee cada ~10 min):** capacidad nominal,
  corriente máxima de carga/descarga que permite el BMS, umbrales de alarma y
  protección de celda y de módulo, y temperatura ambiente y del BMS en los
  modelos que la tienen (la ESM-48150B1 no).
- **Tensión real de las celdas** (suma de los grupos), que sí sigue el estado
  de carga, a diferencia de la tensión de bus.
- **Modelo real** en el nombre del dispositivo (por la capacidad que informa
  el BMS): ESM-48150B1 o ESM-48100B1. Los IDs de entidad existentes no cambian.
- Traducción al **español**.

## Cómo es por dentro una ESM-48150B1

| Dato | Valor |
|---|---|
| Química | LiFePO4 |
| Capacidad nominal | 150 Ah a 48 V, 7,2 kWh (0,2C, 35 °C) |
| Celdas | 22, normalmente en **11S2P** (11 grupos de 2 en paralelo); algunas unidades van en 22S |
| Tensión interna | ~35 V nominal (11 × 3,2 V), ~39 V llena |
| Convertidor | DC/DC interno bidireccional que adapta la cadena de celdas al bus de 48 V; por eso la tensión de bus no indica el estado de carga |
| Tensión nominal / de carga (ficha) | 51,2 V / 56,4 V |
| Corriente máx. (ficha) | 100 A carga / 100 A descarga a 35 °C |
| Límite de carga por defecto del BMS | 0,149C ≈ 22 A |
| Ciclos | 3500 al 85 % de profundidad, 35 °C |
| Peso y medidas | ~65 kg, 442 × 560 × 130 mm |
| Antirrobo | Giroscopio y bloqueo por software si no ve el controlador Huawei |

Por eso Home Assistant muestra **11 "celdas"**: el BMS informa de 11 grupos;
cada uno son dos celdas físicas en paralelo.

Umbrales leídos de módulos reales: celda 3,60 V alarma / 3,90 V protección,
2,50 V protección baja; módulo 54,0 V alarma / 55,0 V protección, 40,5 V
protección baja.

Fuentes: ficha técnica de Huawei, documentación Modbus de
[williamsioSapo/Huawei_Battery_monitor](https://github.com/williamsioSapo/Huawei_Battery_monitor)
y desmontajes publicados en diysolarforum.com.

### Estado de carga corregido

En algunos ESM-48150B1 el BMS deja de cargar (pasa su convertidor a modo
descarga) cuando las celdas llegan a ~3,5 V, antes del punto en el que
recalibra su SOC al 100 %. Ese módulo se queda marcando 10–25 puntos de menos.

Cuando un módulo está **lleno de verdad** (el banco cargando, el módulo en modo
descarga y sin corriente) o el banco entero está lleno, la integración aprende
cuántos puntos le faltan hasta 100 % y los suma a partir de ahí, también
durante la descarga. La corrección se guarda y sobrevive a reinicios. Si el BMS
se recalibra solo (llega a 99–100 %), la corrección se borra.

El sensor original `state_of_charge` no se toca; el corregido es una entidad
aparte. Es una aproximación: compruébala en tu instalación antes de usarla en
automatizaciones críticas.

### "Llena"

Se enciende cuando la tensión de bus de los módulos alcanza la de la opción
**Tensión de bus para batería llena** (53,0 V por defecto) y todos los módulos
han dejado de cargar (corriente < 2 A o en modo descarga) durante 10 minutos.

## Instalación (HACS)

1. HACS → ⋮ → **Repositorios personalizados** → añade
   `https://github.com/Victordps1006/Esm-48150b1`, tipo **Integración**.
2. Busca **Huawei ESM-48150B1**, descárgala y reinicia Home Assistant.
3. Ajustes → Dispositivos y servicios → Añadir integración → *Huawei ESM*.

**Si ya usabas la integración original de GImDX:** en HACS elimina solo la
original (no borres la integración en Ajustes), instala esta y reinicia. Al usar
el mismo dominio, tu configuración, entidades e historial se mantienen.

## Seguridad

El transporte solo permite lecturas (función 03 y la lectura de etiqueta). Las
entidades de control avanzado de la original siguen existiendo, desactivadas
por defecto; **no las actives** salvo que sepas exactamente lo que hacen.

## Créditos

- Protocolo y integración base: [GImDX](https://github.com/GImDX).
- Documentación Modbus de ESM-48150B1:
  [williamsioSapo/Huawei_Battery_monitor](https://github.com/williamsioSapo/Huawei_Battery_monitor).
- Pruebas en un banco real de 10 × ESM-48150B1 (72 kWh) con inversor Deye.

## Desarrollo

```bash
python -m pip install -r requirements-test.txt
pytest
```

La documentación original (en chino) está en `docs/README_original_GImDX.md`.
