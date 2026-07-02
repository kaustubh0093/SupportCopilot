import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import CustomerView from "./routes/CustomerView.jsx";
import AdminView from "./routes/AdminView.jsx";
import { ChatStoreProvider } from "./lib/chatStore.jsx";

export default function App() {
  return (
    <ChatStoreProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/customer" element={<CustomerView />} />
          <Route path="/admin" element={<AdminView />} />
          <Route path="*" element={<Navigate to="/customer" replace />} />
        </Routes>
      </BrowserRouter>
    </ChatStoreProvider>
  );
}
