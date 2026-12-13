-- Schema for the English-to-SQL university database.
-- Uses CREATE TABLE IF NOT EXISTS so initialization is safe to re-run.

CREATE TABLE IF NOT EXISTS departments (
    dept_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    dept_name TEXT    NOT NULL UNIQUE,
    building  TEXT    NOT NULL
);

CREATE TABLE IF NOT EXISTS students (
    student_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name       TEXT    NOT NULL,
    email      TEXT    NOT NULL UNIQUE,
    year       INTEGER NOT NULL CHECK (year BETWEEN 1 AND 4),
    gpa        REAL    NOT NULL CHECK (gpa BETWEEN 0.0 AND 4.0),
    dept_id    INTEGER NOT NULL,
    FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
);

CREATE TABLE IF NOT EXISTS courses (
    course_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT    NOT NULL UNIQUE,
    title       TEXT    NOT NULL,
    credits     INTEGER NOT NULL CHECK (credits > 0),
    dept_id     INTEGER NOT NULL,
    FOREIGN KEY (dept_id) REFERENCES departments(dept_id)
);

CREATE TABLE IF NOT EXISTS enrollments (
    enrollment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id    INTEGER NOT NULL,
    course_id     INTEGER NOT NULL,
    semester      TEXT    NOT NULL,
    grade         REAL    CHECK (grade BETWEEN 0.0 AND 100.0),
    UNIQUE (student_id, course_id, semester),
    FOREIGN KEY (student_id) REFERENCES students(student_id),
    FOREIGN KEY (course_id)  REFERENCES courses(course_id)
);
