-- Sample data for the English-to-SQL university database.
-- Uses explicit primary keys and INSERT OR IGNORE so re-running does not duplicate rows.

INSERT OR IGNORE INTO departments (dept_id, dept_name, building) VALUES
    (1, 'Computer Science', 'Turing Hall'),
    (2, 'Information Technology', 'Hopper Center'),
    (3, 'Mathematics', 'Euler Building');

INSERT OR IGNORE INTO students (student_id, name, email, year, gpa, dept_id) VALUES
    (1, 'Aarav Patel',    'aarav.patel@university.edu',    3, 3.85, 1),
    (2, 'Maya Lin',       'maya.lin@university.edu',       2, 3.60, 1),
    (3, 'Liam O''Connor', 'liam.oconnor@university.edu',   4, 3.40, 2),
    (4, 'Sofia Martinez', 'sofia.martinez@university.edu', 3, 3.92, 2),
    (5, 'Noah Kim',       'noah.kim@university.edu',       1, 3.15, 3),
    (6, 'Priya Nair',     'priya.nair@university.edu',     3, 3.70, 1);

INSERT OR IGNORE INTO courses (course_id, course_code, title, credits, dept_id) VALUES
    (1, 'CS101',   'Introduction to Programming', 4, 1),
    (2, 'CS204',   'Database Management Systems', 4, 1),
    (3, 'IT301',   'Computer Networks',           3, 2),
    (4, 'IT305',   'Web Application Security',    3, 2),
    (5, 'MATH201', 'Discrete Mathematics',        4, 3);

INSERT OR IGNORE INTO enrollments (enrollment_id, student_id, course_id, semester, grade) VALUES
    (1,  1, 1, 'Fall 2025',   94.0),
    (2,  1, 2, 'Spring 2026', 91.5),
    (3,  2, 1, 'Fall 2025',   88.0),
    (4,  2, 5, 'Spring 2026', 84.5),
    (5,  3, 3, 'Fall 2025',   82.0),
    (6,  3, 4, 'Spring 2026', 86.5),
    (7,  4, 2, 'Fall 2025',   95.5),
    (8,  4, 3, 'Spring 2026', 92.0),
    (9,  5, 5, 'Fall 2025',   78.5),
    (10, 6, 2, 'Spring 2026', NULL);
