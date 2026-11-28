CLASS zcl_fl_seed DEFINITION
  PUBLIC FINAL CREATE PUBLIC.
  PUBLIC SECTION.
    INTERFACES if_oo_adt_classrun.
ENDCLASS.

CLASS zcl_fl_seed IMPLEMENTATION.
  METHOD if_oo_adt_classrun~main.
    DATA today TYPE d.
    today = cl_abap_context_info=>get_system_date( ).

    DATA orders TYPE STANDARD TABLE OF zfl_wo WITH EMPTY KEY.
    orders = VALUE #(
      ( order_id = 'WO-1001' site = 'PAT01' asset = 'PUMP-07'
        description = 'Replace transfer pump seal'
        status = 'OPEN' priority = 1 due_date = today - 6 )
      ( order_id = 'WO-1002' site = 'PAT01' asset = 'VALVE-12'
        description = 'Inspect isolation valve'
        status = 'IN_PROGRESS' priority = 2 due_date = today - 2 )
      ( order_id = 'WO-1003' site = 'PAT01' asset = 'GEN-03'
        description = 'Inspect backup generator'
        status = 'OPEN' priority = 2 due_date = today + 3 )
      ( order_id = 'WO-1004' site = 'PAT01' asset = 'TANK-01'
        description = 'Inspect tank level sensor'
        status = 'CLOSED' priority = 1 due_date = today - 8 )
      ( order_id = 'WO-1005' site = 'PAT02' asset = 'PUMP-11'
        description = 'Check transfer pump vibration'
        status = 'OPEN' priority = 1 due_date = today - 4 )
      ( order_id = 'WO-1006' site = 'PAT02' asset = 'METER-09'
        description = 'Calibrate flow meter'
        status = 'OPEN' priority = 3 due_date = today + 5 )
    ).

    MODIFY zfl_wo FROM TABLE @orders.
    DATA(saved_count) = sy-dbcnt.
    COMMIT WORK.
    out->write( |Seeded { saved_count } demo work orders.| ).
  ENDMETHOD.
ENDCLASS.
