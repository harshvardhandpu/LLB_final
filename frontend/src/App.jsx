import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { useState } from 'react';
import Login from './components/Login';
import Register from './components/Register';
import Analyzer from './components/Analyzer';

function App() {
  // Restore a previous session from localStorage on first render
  const [session, setSession] = useState(() => {
    try {
      const token = localStorage.getItem('token');
      const storedUser = localStorage.getItem('user');
      const user = storedUser ? JSON.parse(storedUser) : null;
      return token && user ? { token, user } : null;
    } catch {
      return null;
    }
  });
  const handleLogin = (userData, token) => {
    localStorage.setItem('token', token);
    localStorage.setItem('user', JSON.stringify(userData));
    setSession({ token, user: userData });
  };

  const handleLogout = () => {
    if (localStorage.getItem('token') === session?.token) {
      localStorage.removeItem('token');
      localStorage.removeItem('user');
    }
    setSession(null);
  };

  return (
    <BrowserRouter>
      <Routes>
        <Route
          path="/login"
          element={session ? <Navigate to="/" /> : <Login onLogin={handleLogin} />}
        />
        <Route
          path="/register"
          element={session ? <Navigate to="/" /> : <Register onLogin={handleLogin} />}
        />
        <Route
          path="/"
          element={session ? <Analyzer {...session} onLogout={handleLogout} /> : <Navigate to="/login" />}
        />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
