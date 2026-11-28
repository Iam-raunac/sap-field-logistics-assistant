@EndUserText.label : 'Field logistics demo work orders'
@AbapCatalog.enhancement.category : #NOT_EXTENSIBLE
@AbapCatalog.tableCategory : #TRANSPARENT
@AbapCatalog.deliveryClass : #A
@AbapCatalog.dataMaintenance : #RESTRICTED
define table zfl_wo {
  key client  : abap.clnt not null;
  key order_id : abap.char(12) not null;
  site          : abap.char(12) not null;
  asset         : abap.char(20) not null;
  description   : abap.char(80) not null;
  status        : abap.char(12) not null;
  priority      : abap.int4 not null;
  due_date      : abap.datn not null;
}
