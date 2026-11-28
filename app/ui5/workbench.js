sap.ui.define([
  "sap/m/App", "sap/m/Button", "sap/m/CheckBox", "sap/m/Column", "sap/m/ColumnListItem",
  "sap/m/HBox", "sap/m/Input", "sap/m/Label", "sap/m/Link", "sap/m/MessageStrip",
  "sap/m/ObjectStatus", "sap/m/Page", "sap/m/Table", "sap/m/Text", "sap/m/Title", "sap/m/VBox",
  "sap/ui/model/json/JSONModel"
], function (
  App, Button, CheckBox, Column, ColumnListItem, HBox, Input, Label, Link, MessageStrip,
  ObjectStatus, Page, Table, Text, Title, VBox, JSONModel
) {
  "use strict";

  const state = new JSONModel({orders: [], busy: false, summary: "", alert: ""});
  const site = new Input("site-input", {width: "9rem", maxLength: 12, placeholder: "e.g. PAT01", submit: load});
  const overdue = new CheckBox("overdue-only", {text: "Overdue only"});
  const critical = new CheckBox("critical-only", {text: "Priority 1 only"});
  const message = new MessageStrip({
    text: "{/alert}", visible: "{= !!%{/alert} }", type: "Error", showIcon: true
  });

  async function load() {
    if (state.getProperty("/busy")) return;
    const siteCode = site.getValue().trim().toUpperCase();
    state.setProperty("/alert", "");
    if (siteCode && !/^[A-Z0-9]{2,12}$/.test(siteCode)) {
      state.setProperty("/alert", "Enter a site code using 2 to 12 letters or digits.");
      return;
    }
    const filters = new URLSearchParams();
    if (siteCode) filters.set("site", siteCode);
    if (overdue.getSelected()) filters.set("overdue_only", "true");
    if (critical.getSelected()) filters.set("max_priority", "1");

    state.setProperty("/busy", true);
    try {
      const response = await fetch("/api/work-orders?" + filters.toString());
      const payload = await response.json();
      if (!response.ok) {
        const detail = typeof payload.detail === "string" ? payload.detail : "Invalid filter.";
        throw new Error(detail);
      }
      state.setProperty("/orders", payload.orders);
      const source = payload.data_source === "sap_odata" ? "SAP OData" : "Demo OData fixtures";
      const more = payload.additional_page ? " More results are available. Refine the filters." : "";
      state.setProperty("/summary", source + " · Showing " + payload.orders.length + " work order(s)." + more);
    } catch (error) {
      state.setProperty("/orders", []);
      state.setProperty("/summary", "");
      state.setProperty("/alert", error.message);
    } finally {
      state.setProperty("/busy", false);
    }
  }

  const columns = [
    ["Work order", false], ["Site", false], ["Asset", true], ["Maintenance task", true],
    ["Status", true], ["Priority", false], ["Due date", false]
  ];
  const table = new Table("work-orders-table", {
    busy: "{/busy}", noDataText: "No active orders match these filters.",
    columns: columns.map(([label, popin]) => new Column({
      header: new Text({text: label}),
      demandPopin: popin, minScreenWidth: popin ? "Tablet" : ""
    })),
    items: {
      path: "/orders", templateShareable: false,
      template: new ColumnListItem({cells: [
        new Text({text: "{OrderId}"}), new Text({text: "{Site}"}), new Text({text: "{Asset}"}),
        new Text({text: "{Description}"}), new Text({text: "{Status}"}),
        new ObjectStatus({text: "{= 'P' + %{Priority} }", state: "{= %{Priority} === 1 ? 'Error' : 'None' }"}),
        new Text({text: "{DueDate}"})
      ]})
    }
  });
  const filters = new HBox({alignItems: "Center", wrap: "Wrap", items: [
    new Label({text: "Site", labelFor: site}).addStyleClass("sapUiTinyMarginEnd"),
    site.addStyleClass("sapUiSmallMarginEnd"), overdue, critical,
    new Button({text: "Apply filters", type: "Emphasized", enabled: "{= !%{/busy} }", press: load})
      .addStyleClass("sapUiTinyMarginBegin")
  ]});
  const page = new Page({title: "Field Logistics", content: [
    new VBox({items: [
      new Title({text: "Work orders", level: "H2"}),
      new Link({text: "Open the AI assistant", href: "/"}).addStyleClass("sapUiSmallMarginBottom"),
      filters,
      message.addStyleClass("sapUiTinyMarginTop"),
      new Text({text: "{/summary}"}).addStyleClass("sapUiSmallMarginTop"),
      table
    ]}).addStyleClass("sapUiSmallMargin")
  ]});
  new App({pages: [page]}).setModel(state).placeAt("content");
  void load();
});
