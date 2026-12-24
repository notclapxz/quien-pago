-- Los importes son céntimos enteros. Un «libro» es un mes de una empresa: sus facturas y lo que le entró.

create table libro (
  id      uuid primary key default gen_random_uuid(),
  nombre  text not null,
  corte   date not null,                      -- hasta qué día llegan los archivos; nadie mira el reloj
  propio  boolean not null default false,     -- de quien lo usa en su computadora: no se borra solo
  cambios integer not null default 0,         -- cuántas veces se tocó: una copia de la demo tiene tope
  creado  timestamptz not null default now(),
  usado   timestamptz not null default now()
);

-- Cuánto pidió cada visitante en los últimos minutos. Guarda una huella, no la dirección, y se borra a la hora.
create table visita (
  quien  text not null,
  que    text not null check (que in ('copia', 'peticion')),
  desde  timestamptz not null default now(),
  veces  integer not null default 1,
  primary key (quien, que)
);

create table factura (
  libro         uuid not null references libro on delete cascade,
  numero        text not null,
  cliente       text not null,
  doc           text not null check (doc ~ '^(\d{8}|\d{11})$'),
  emision       date not null,
  vence         date not null check (vence >= emision),
  moneda        text not null check (moneda in ('PEN', 'USD')),
  total         bigint not null check (total > 0),
  nota_credito  bigint not null default 0 check (nota_credito between 0 and total),
  detraccion    numeric(5, 2) check (detraccion > 0 and detraccion < 100),
  retencion     numeric(5, 2) check (retencion > 0 and retencion < 100),
  anulada       boolean not null default false,

  -- Los mueve solo el disparador de «aplicacion». Cada céntimo de la factura acaba en un único sitio:
  -- llegó, lo descontaron (detracción o retención) o falta.
  cobrado       bigint not null default 0 check (cobrado >= 0),
  descontado    bigint not null default 0 check (descontado >= 0),

  primary key (libro, numero),
  constraint factura_no_lleva_las_dos check (detraccion is null or retencion is null),
  constraint factura_no_se_cobra_de_mas check (cobrado + descontado <= total - nota_credito),
  constraint factura_anulada_no_se_cobra check (not anulada or cobrado + descontado = 0)
);

create table cuota (
  libro    uuid not null,
  factura  text not null,
  orden    smallint not null,
  vence    date not null,
  importe  bigint not null check (importe > 0),
  primary key (libro, factura, orden),
  foreign key (libro, factura) references factura on delete cascade
);

-- Una fila de un archivo, tal como la escribió el banco o Yape. Negativa si el dinero salió.
create table abono (
  libro      uuid not null references libro on delete cascade,
  id         text not null,
  fuente     text not null check (fuente in ('banco', 'yape')),
  fecha      date not null,
  hora       time,
  moneda     text not null check (moneda in ('PEN', 'USD')),
  importe    bigint not null check (importe <> 0),
  texto      text not null,
  mensaje    text not null default '',
  operacion  text not null default '',
  primary key (libro, id)
);

-- Dinero que entró de verdad. Un Yape que cae en la cuenta sale en los dos archivos: es un pago con dos filas.
create table pago (
  libro     uuid not null references libro on delete cascade,
  id        integer not null,
  moneda    text not null check (moneda in ('PEN', 'USD')),
  importe   bigint not null check (importe > 0),
  aplicado  bigint not null default 0 check (aplicado >= 0),
  descarte  text check (descarte in ('ajeno', 'repetido', 'devuelto')),  -- por qué no paga ninguna factura
  a_mano    boolean not null default false,   -- una persona deshizo lo que decidió el programa: ahora decide ella
  primary key (libro, id),
  constraint pago_no_se_aplica_dos_veces check (aplicado <= importe),
  constraint pago_descartado_no_paga check (descarte is null or aplicado = 0)
);

create table pago_fila (
  libro  uuid not null,
  pago   integer not null,
  abono  text not null,
  primary key (libro, abono),                 -- la misma fila no puede contar como dinero dos veces
  foreign key (libro, pago) references pago on delete cascade,
  foreign key (libro, abono) references abono on delete cascade
);

-- Qué pago puso cuánto en qué factura. No se borra ni se corrige: se deshace, y queda escrito.
create table aplicacion (
  libro         uuid not null,
  id            bigint generated always as identity,
  pago          integer not null,
  factura       text not null,
  del_pago      bigint not null check (del_pago > 0),         -- en la moneda del pago
  a_la_factura  bigint not null check (a_la_factura > 0),     -- en la moneda de la factura
  descontado    bigint not null default 0 check (descontado >= 0),
  regla         text not null,
  frase         text not null,
  quien         text not null check (quien in ('programa', 'persona')),
  creada        timestamptz not null default now(),
  deshecha      timestamptz,
  primary key (libro, id),
  foreign key (libro, pago) references pago on delete cascade,
  foreign key (libro, factura) references factura on delete cascade
);

create unique index aplicacion_una_por_pareja on aplicacion (libro, pago, factura) where deshecha is null;

-- Lo que una persona ya confirmó: cuando paga este nombre, paga este cliente.
create table conocido (
  libro  uuid not null references libro on delete cascade,
  texto  text not null,
  doc    text not null,
  primary key (libro, texto, doc)
);
