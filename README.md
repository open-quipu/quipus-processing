# Quipus Processing

Genera `reto.sqlite` y `cuerda.csv` para [`open-quipu/quipus`](https://github.com/open-quipu/quipus). La base resultante tiene dos tablas: `quipu` y `cuerda`.

## Reproducir

Requiere Python 3.9 o posterior con una versión de SQLite que admita funciones JSON. No requiere instalar paquetes de Python.

1. Descarga y descomprime [Open Khipu Repository 2.1.0](https://doi.org/10.5281/zenodo.18025748). Su carpeta `data/` debe contener `khipu.db` y `KH0002_0010/AS1-AS9.db`.
2. Desde este repositorio, ejecuta:

   ```sh
   python3 build.py --okr-dir /ruta/open-khipu-repository-2.1.0/data
   ```

El programa verifica las huellas SHA-256 de los dos archivos fuente y escribe `dist/reto.sqlite` y `dist/cuerda.csv`. Usa `--output` para indicar otra carpeta. El resultado contiene 600 quipus y 52 706 cuerdas. El CSV se puede comparar byte a byte con el publicado. Para SQLite, compara el esquema y las filas: la disposición binaria del archivo puede variar con la versión de SQLite.

## Entradas y reglas

- **SQLite del OKR:** aporta los ordinales, niveles, clasificaciones, IDs de grupo, espaciado y contribuciones numéricas originales. El espaciado se une por `CLUSTER_ID` dentro de cada archivo fuente, sin calcular una distancia nueva.
- **[`inputs/curation.sqlite`](./inputs/curation.sqlite):** instantánea de la selección de Ecosistema del Quipu. Contiene el inventario QU, los vínculos inequívocos a fichas KH, las relaciones de padre aceptadas, los IDs de nudos aceptados y las expresiones de color aceptadas en orden de intervalo. También fija los enlaces del Khipu Field Guide, para que regenerar los datos no dependa del estado actual del sitio.
- **Valor y color:** el total se calcula solo si todos los nudos fuente están aceptados y sus contribuciones son enteros positivos. El color conserva las expresiones aceptadas, en orden, y marca los registros incompletos como parciales. Los campos ausentes quedan en `NULL`.

La instantánea se obtuvo del inventario y las relaciones de ficha de la exportación del hackatón, de las tablas `research_cord`, `research_cord_parent`, `research_knot` y `research_color` de la base curada, y de los enlaces fijados para esta publicación. Las fichas compartidas entre segmentos no se asignan por suposición. La instantánea no contiene las tablas finales del dataset.

Licencia [MIT](./LICENSE). Las fuentes del OKR conservan su [aviso de licencia original](./LICENSE-OKR.txt).
