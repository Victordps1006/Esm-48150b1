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
- Traducción al **español**.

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
