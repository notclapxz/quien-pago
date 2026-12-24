-- Que un pago no se aplique dos veces lo impide la base, también con dos personas confirmando a la vez.
--
-- El acumulado vive en la fila del pago y en la de la factura, y un CHECK le pone el tope. El segundo que llega
-- espera a que termine el primero y suma sobre el valor ya cambiado. Un disparador que sumara las aplicaciones sin
-- tocar esas filas dejaría pasar a los dos: ninguno ve lo que el otro no ha confirmado.

create function aplicacion_mueve_los_saldos() returns trigger
language plpgsql as $$
declare
  signo integer := 1;
begin
  if tg_op = 'UPDATE' then
    if old.deshecha is not null or new.deshecha is null
       or (to_jsonb(new) - 'deshecha') is distinct from (to_jsonb(old) - 'deshecha') then
      raise exception 'Una aplicación solo se puede deshacer, y una sola vez' using errcode = 'restrict_violation';
    end if;
    signo := -1;
  elsif new.deshecha is not null then
    raise exception 'Una aplicación no nace deshecha' using errcode = 'restrict_violation';
  end if;

  -- Siempre el pago antes que la factura: si dos transacciones tocan lo mismo, esperan en el mismo orden.
  update pago set aplicado = aplicado + signo * new.del_pago
   where libro = new.libro and id = new.pago;
  update factura set cobrado = cobrado + signo * new.a_la_factura, descontado = descontado + signo * new.descontado
   where libro = new.libro and numero = new.factura;
  return new;
end $$;

create trigger aplicacion_mueve_los_saldos
  before insert or update on aplicacion
  for each row execute function aplicacion_mueve_los_saldos();

-- Borrar una aplicación dejaría los saldos sin su porqué. Solo se van con el libro entero.
create function aplicacion_no_se_borra() returns trigger
language plpgsql as $$
begin
  if exists (select from pago where libro = old.libro and id = old.pago) then
    raise exception 'Una aplicación no se borra: se deshace' using errcode = 'restrict_violation';
  end if;
  return old;
end $$;

create trigger aplicacion_no_se_borra
  before delete on aplicacion
  for each row execute function aplicacion_no_se_borra();
