import { Route, Routes } from "react-router-dom";
import { IngestionEventProvider } from "./components/knowledge-base/IngestionEventProvider";
import AppShellLayout from "./components/layout/AppShellLayout";
import ChatPage from "./routes/ChatPage";
import ContractsPage from "./routes/ContractsPage";
import KnowledgeBasePage from "./routes/KnowledgeBasePage";
import KnowledgeFileDetailPage from "./routes/KnowledgeFileDetailPage";
import UserProfilePage from "./routes/UserProfilePage";

function App() {
  return (
    <IngestionEventProvider>
      <Routes>
        <Route element={<AppShellLayout />}>
          <Route index element={<ChatPage />} />
          <Route path="/chat" element={<ChatPage />} />
          <Route path="/knowledge-base" element={<KnowledgeBasePage />} />
          <Route path="/knowledge-base/files/:fileId" element={<KnowledgeFileDetailPage />} />
          <Route path="/contracts" element={<ContractsPage />} />
          <Route path="/profile" element={<UserProfilePage />} />
        </Route>
      </Routes>
    </IngestionEventProvider>
  );
}

export default App;
