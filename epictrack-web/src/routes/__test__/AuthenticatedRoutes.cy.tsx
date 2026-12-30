import React from "react";
import { EnhancedStore, configureStore } from "@reduxjs/toolkit";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import AuthenticatedRoutes from "routes/AuthenticatedRoutes";
import { RootState } from "store";
import { workTemplatesApi } from "api/workTemplates";
import { ROLES } from "constants/application-constant";

const makeStore = (userState: any) => {
  const state = {
    user: {
      isAuthorized: true,
      authentication: {
        authenticated: true,
      },
      userDetail: {},
      ...userState,
    },
    uiState: {},
    loadingState: {},
  };

  // A partial state, so typed as cy.mount's store.
  return configureStore({
    reducer: () => state,
    preloadedState: state,
  }) as unknown as EnhancedStore<RootState>;
};

describe("AuthenticatedRoutes", () => {
  beforeEach(() => {
    window.sessionStorage.clear();
  });

  it("redirects authenticated but unauthorized users to /unauthorized", () => {
    const store = makeStore({
      isAuthorized: false,
      authentication: { authenticated: true },
    });

    cy.mount(
      <MemoryRouter initialEntries={["/any"]}>
        <Routes>
          <Route path="*" element={<AuthenticatedRoutes />} />
          <Route path="/unauthorized" element={<div>Unauthorized Page</div>} />
        </Routes>
      </MemoryRouter>,
      { reduxStore: store },
    );

    cy.contains("Unauthorized Page").should("exist");
  });

  it("redirects to session redirectUrl and clears it", () => {
    cy.window().then((win) => {
      cy.spy(win.sessionStorage, "removeItem").as("removeItem");
      win.sessionStorage.setItem("redirectUrl", "/redirect-target");
    });

    const store = makeStore({
      isAuthorized: true,
      authentication: { authenticated: true },
    });

    cy.mount(
      <MemoryRouter initialEntries={["/any"]}>
        <Routes>
          <Route path="*" element={<AuthenticatedRoutes />} />
          <Route path="/redirect-target" element={<div>Redirect Target</div>} />
        </Routes>
      </MemoryRouter>,
      { reduxStore: store },
    );

    cy.contains("Redirect Target").should("exist");
    cy.get("@removeItem").should("have.been.calledWith", "redirectUrl");
  });

  describe("the work templates", () => {
    const mountAs = (roles: string[]) => {
      cy.stub(workTemplatesApi, "list").resolves([]);
      cy.mount(
        <MemoryRouter initialEntries={["/admin/work-templates"]}>
          <Routes>
            <Route path="*" element={<AuthenticatedRoutes />} />
            <Route
              path="/unauthorized"
              element={<div>Unauthorized Page</div>}
            />
          </Routes>
        </MemoryRouter>,
        { reduxStore: makeStore({ userDetail: { roles } }) },
      );
    };

    it("are for template managers", () => {
      mountAs([ROLES.MANAGE_TEMPLATES]);
      cy.contains("Published Version").should("exist");
    });

    it("send anyone else to the unauthorized page", () => {
      mountAs([ROLES.EXTENDED_EDIT]);
      cy.contains("Unauthorized Page").should("exist");
    });
  });
});
