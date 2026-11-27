CREATE TABLE quipu (
    codigo_qu TEXT NOT NULL PRIMARY KEY,
    alias TEXT,
    museo TEXT,
    procedencia TEXT,
    codigos_kh TEXT NOT NULL DEFAULT '[]'
        CHECK (json_valid(codigos_kh) AND json_type(codigos_kh) = 'array'),
    url_imagen TEXT
) WITHOUT ROWID;

CREATE TABLE cuerda (
    id_cuerda TEXT NOT NULL PRIMARY KEY,
    codigo_qu TEXT NOT NULL REFERENCES quipu(codigo_qu),
    indice_ficha INTEGER NOT NULL CHECK (indice_ficha > 0),
    orden_registrado INTEGER,
    valor_total INTEGER,
    patron_cromatico TEXT,
    estado_valor TEXT NOT NULL CHECK (
        estado_valor IN ('disponible', 'sin_nudos', 'nudos_omitidos', 'contribucion_no_valida')
    ),
    estado_color TEXT NOT NULL CHECK (estado_color IN ('completo', 'parcial', 'ausente')),
    nivel_okr INTEGER NOT NULL CHECK (nivel_okr <> 0),
    id_cuerda_padre TEXT REFERENCES cuerda(id_cuerda) DEFERRABLE INITIALLY DEFERRED,
    clasificacion_okr TEXT,
    id_grupo_okr INTEGER,
    espaciado_grupo_cm REAL
);

CREATE INDEX cuerda_por_padre ON cuerda(id_cuerda_padre, orden_registrado, id_cuerda)
    WHERE id_cuerda_padre IS NOT NULL;
CREATE INDEX cuerda_por_ficha ON cuerda(codigo_qu, indice_ficha, nivel_okr, orden_registrado, id_cuerda);
