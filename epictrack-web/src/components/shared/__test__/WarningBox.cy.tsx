import WarningBox from "../warningBox";
import { CypressStubFunction } from "../../../../cypress/support/common";

describe("WarningBox", () => {
  let onCloseHandler: CypressStubFunction;

  beforeEach(() => {
    onCloseHandler = cy.stub();
    cy.mount(
      <WarningBox
        title="Test Title"
        isTitleBold={true}
        subTitle="Test Subtitle"
        onCloseHandler={onCloseHandler}
      />,
    );
  });

  it("renders the title and subtitle", () => {
    cy.get('[data-cy="warning-box-title"]').should("contain", "Test Title");
    cy.get('[data-cy="warning-box-subtitle"]').should(
      "contain",
      "Test Subtitle",
    );
  });

  it("calls the onCloseHandler when the close button is clicked", () => {
    cy.get("button").click();
    cy.wrap(onCloseHandler).should("be.calledOnce");
  });
});

describe("WarningBox with a regular title", () => {
  it("spaces a wrapped title's lines for its smaller text", () => {
    cy.mount(
      <div style={{ width: "240px" }}>
        <WarningBox
          title="Selecting this date will extend subsequent Milestones beyond the legislated time limit."
          isTitleBold={false}
        />
      </div>,
    );
    cy.get('[data-cy="warning-box-title"]').then(($title) => {
      const style = getComputedStyle($title[0]);
      expect(style.fontSize).to.equal("14px");
      expect(
        parseFloat(style.lineHeight) / parseFloat(style.fontSize),
      ).to.be.within(1.2, 1.6);
    });
  });
});
