import TrackDialog from "../TrackDialog";

describe("TrackDialog", () => {
  it("renders the correct dialog title", () => {
    cy.mount(<TrackDialog open={true} dialogTitle="Test Dialog" />);
    cy.get(".modal-header").contains("Test Dialog").should("be.visible");
  });

  it("renders the correct dialog content", () => {
    cy.mount(
      <TrackDialog
        open={true}
        dialogTitle="Test Dialog"
        dialogContentText="Test Content"
      />,
    );
    cy.get('div[role="dialog"]').contains("Test Content").should("be.visible");
  });

  it("scrolls only its content, keeping its title and buttons in view", () => {
    cy.viewport(800, 400);
    cy.mount(
      <TrackDialog
        open={true}
        dialogTitle="Tall Dialog"
        okButtonText="Save"
        isActionsRequired
        fullWidth
      >
        <div style={{ minHeight: 1000 }}>Tall content</div>
      </TrackDialog>,
    );
    cy.contains("button", "Save").should("be.visible");
    cy.get(".MuiDialog-paper").should(($paper) => {
      const paper = $paper[0];
      expect(paper.scrollHeight).to.be.at.most(paper.clientHeight);
      expect(paper.scrollWidth).to.be.at.most(paper.clientWidth);
    });
    cy.get(".MuiDialogContent-root").should(($content) =>
      expect($content[0].scrollHeight).to.be.greaterThan(
        $content[0].clientHeight,
      ),
    );
  });

  it("keeps its own props off the dialog's DOM", () => {
    cy.mount(
      <TrackDialog
        open={true}
        dialogTitle="Test Dialog"
        formId="test-form"
        okButtonText="Save"
        isActionsRequired
      />,
    );
    cy.contains("button", "Save").should("be.visible");
    cy.get(".MuiDialog-root").should(($root) => {
      ["dialogtitle", "formid", "okbuttontext"].forEach((name) =>
        expect($root).not.to.have.attr(name),
      );
    });
  });
});
