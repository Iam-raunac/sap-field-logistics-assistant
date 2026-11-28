@EndUserText.label: 'Field logistics work orders'
@AccessControl.authorizationCheck: #NOT_REQUIRED
@Metadata.allowExtensions: true
define view entity ZI_FL_WORKORDER
  as select from zfl_wo
{
  @EndUserText.label: 'Work order'
  key order_id    as OrderId,
  @EndUserText.label: 'Site'
      site        as Site,
  @EndUserText.label: 'Asset'
      asset       as Asset,
  @EndUserText.label: 'Maintenance task'
      description as Description,
  @EndUserText.label: 'Status'
      status      as Status,
  @EndUserText.label: 'Priority'
      priority    as Priority,
  @EndUserText.label: 'Due date'
      due_date    as DueDate
}
